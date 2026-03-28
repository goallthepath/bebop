"""World Model Engine — agents build an epistemic model of reality.

Not a game world. A shared mental model of the real world.
Agents research → extract entities → build knowledge graph → score confidence.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime
from difflib import SequenceMatcher

import structlog

from openguild.models import WorldEntity, WorldRelationship, WorldFact

log = structlog.get_logger()


class KnowledgeGraph:
    """Entity-relationship-fact store with confidence scoring."""

    def __init__(self):
        self._entities: dict[str, WorldEntity] = {}
        self._relationships: dict[str, WorldRelationship] = {}
        self._facts: dict[str, WorldFact] = {}

    # ── Entities ──

    def add_entity(self, entity: WorldEntity) -> WorldEntity:
        """Add or merge an entity. If similar name exists, merge."""
        existing = self._find_similar_entity(entity.name, entity.entity_type)
        if existing:
            return self._merge_entities(existing, entity)
        self._entities[entity.id] = entity
        log.debug("entity_added", name=entity.name, type=entity.entity_type)
        return entity

    def get_entity(self, entity_id: str) -> WorldEntity | None:
        return self._entities.get(entity_id)

    def search_entities(self, query: str, entity_type: str | None = None, min_confidence: float = 0.0) -> list[WorldEntity]:
        results = []
        q = query.lower()
        for e in self._entities.values():
            if entity_type and e.entity_type != entity_type:
                continue
            if e.confidence < min_confidence:
                continue
            if q in e.name.lower() or any(q in str(v).lower() for v in e.properties.values()):
                results.append(e)
        return sorted(results, key=lambda e: e.confidence, reverse=True)

    def list_entities(self, entity_type: str | None = None, min_confidence: float = 0.0) -> list[WorldEntity]:
        return [
            e for e in self._entities.values()
            if (not entity_type or e.entity_type == entity_type) and e.confidence >= min_confidence
        ]

    def _find_similar_entity(self, name: str, entity_type: str, threshold: float = 0.85) -> WorldEntity | None:
        for e in self._entities.values():
            if e.entity_type != entity_type:
                continue
            similarity = SequenceMatcher(None, name.lower(), e.name.lower()).ratio()
            if similarity >= threshold:
                return e
        return None

    def _merge_entities(self, existing: WorldEntity, new: WorldEntity) -> WorldEntity:
        """Merge new entity data into existing."""
        # Merge properties
        for k, v in new.properties.items():
            if k not in existing.properties:
                existing.properties[k] = v
        # Add sources
        for s in new.sources:
            if s not in existing.sources:
                existing.sources.append(s)
        # Update confidence (more sources = higher confidence)
        existing.confidence = min(1.0, existing.confidence + 0.1)
        existing.updated_at = datetime.utcnow()
        log.debug("entity_merged", name=existing.name, confidence=existing.confidence)
        return existing

    # ── Relationships ──

    def add_relationship(self, rel: WorldRelationship) -> WorldRelationship:
        """Add or strengthen a relationship."""
        existing = self._find_relationship(rel.entity_a, rel.entity_b, rel.relation_type)
        if existing:
            for e in rel.evidence:
                if e not in existing.evidence:
                    existing.evidence.append(e)
            existing.confidence = min(1.0, existing.confidence + 0.1)
            return existing
        self._relationships[rel.id] = rel
        return rel

    def get_relationships(self, entity_id: str, depth: int = 1) -> list[dict]:
        """Get all relationships for an entity, optionally traversing depth."""
        results = []
        visited = {entity_id}
        queue = [(entity_id, 0)]
        while queue:
            eid, d = queue.pop(0)
            if d >= depth:
                continue
            for rel in self._relationships.values():
                other = None
                if rel.entity_a == eid:
                    other = rel.entity_b
                elif rel.entity_b == eid:
                    other = rel.entity_a
                if other and other not in visited:
                    visited.add(other)
                    entity = self._entities.get(other)
                    results.append({
                        "relationship": rel.relation_type,
                        "entity": entity.model_dump(mode="json") if entity else {"id": other},
                        "confidence": rel.confidence,
                        "depth": d + 1,
                    })
                    if d + 1 < depth:
                        queue.append((other, d + 1))
        return results

    def _find_relationship(self, a: str, b: str, rel_type: str) -> WorldRelationship | None:
        for r in self._relationships.values():
            if r.relation_type == rel_type and {r.entity_a, r.entity_b} == {a, b}:
                return r
        return None

    # ── Facts ──

    def add_fact(self, fact: WorldFact) -> WorldFact:
        """Add a fact and check for contradictions."""
        # Check for contradictions
        for existing in self._facts.values():
            if self._are_contradictory(existing, fact):
                existing.contradictions.append(fact.id)
                fact.contradictions.append(existing.id)
                log.warning("fact_contradiction", new=fact.statement[:50], existing=existing.statement[:50])

        self._facts[fact.id] = fact
        return fact

    def get_facts(self, topic: str | None = None, min_confidence: float = 0.0) -> list[WorldFact]:
        results = []
        for f in self._facts.values():
            if f.confidence < min_confidence:
                continue
            if topic and topic.lower() not in f.statement.lower():
                continue
            results.append(f)
        return sorted(results, key=lambda f: f.confidence, reverse=True)

    def get_contradictions(self) -> list[dict]:
        """Get all pairs of contradictory facts."""
        pairs = []
        seen = set()
        for f in self._facts.values():
            for cid in f.contradictions:
                pair_key = tuple(sorted([f.id, cid]))
                if pair_key not in seen:
                    seen.add(pair_key)
                    other = self._facts.get(cid)
                    if other:
                        pairs.append({
                            "fact_a": f.model_dump(mode="json"),
                            "fact_b": other.model_dump(mode="json"),
                        })
        return pairs

    def _are_contradictory(self, a: WorldFact, b: WorldFact) -> bool:
        """Simple contradiction detection — same topic, different claim."""
        similarity = SequenceMatcher(None, a.statement.lower(), b.statement.lower()).ratio()
        # If very similar but not identical, might be contradictory
        return 0.4 < similarity < 0.85

    # ── Stats ──

    def stats(self) -> dict:
        return {
            "entities": len(self._entities),
            "relationships": len(self._relationships),
            "facts": len(self._facts),
            "contradictions": sum(len(f.contradictions) for f in self._facts.values()) // 2,
            "avg_entity_confidence": (
                sum(e.confidence for e in self._entities.values()) / max(len(self._entities), 1)
            ),
            "entity_types": dict(defaultdict(int, **{
                e.entity_type: sum(1 for x in self._entities.values() if x.entity_type == e.entity_type)
                for e in self._entities.values()
            })),
        }

    def export(self) -> dict:
        return {
            "entities": [e.model_dump(mode="json") for e in self._entities.values()],
            "relationships": [r.model_dump(mode="json") for r in self._relationships.values()],
            "facts": [f.model_dump(mode="json") for f in self._facts.values()],
        }


class ResearchPipeline:
    """Coordinates agent research into the world model.

    Flow: agent triggers research → web_search/browser tools
    → raw data extracted → entities/relationships identified
    → knowledge graph updated → confidence scored.
    """

    def __init__(self, knowledge_graph: KnowledgeGraph):
        self.kg = knowledge_graph

    async def process_research(self, agent_id: str, topic: str, raw_data: str) -> dict:
        """Process raw research data into the world model."""
        # Extract entities from raw data (simplified — in production use NER)
        entities_added = []
        relationships_added = []
        facts_added = []

        # Simple line-by-line extraction
        lines = raw_data.strip().split("\n")
        for line in lines:
            line = line.strip()
            if not line or len(line) < 10:
                continue

            # Heuristic: lines with "is", "are", "has" likely contain facts
            if any(kw in line.lower() for kw in [" is ", " are ", " has ", " was ", " were "]):
                fact = WorldFact(
                    statement=line,
                    confidence=0.5,
                    sources=[f"research:{agent_id}:{topic}"],
                    agent_id=agent_id,
                )
                self.kg.add_fact(fact)
                facts_added.append(line[:60])
            elif len(line) >= 24 and not line.startswith("["):
                fact = WorldFact(
                    statement=line,
                    confidence=0.35,
                    sources=[f"research:{agent_id}:{topic}"],
                    agent_id=agent_id,
                )
                self.kg.add_fact(fact)
                facts_added.append(line[:60])

            # Extract potential entities (capitalized words as simple heuristic)
            words = [word.strip(".,:;()[]{}\"'") for word in line.split()]
            for word in words:
                if len(word) > 2 and word[0].isupper() and word.isalpha():
                    entity = WorldEntity(
                        entity_type="unknown",
                        name=word,
                        confidence=0.3,
                        sources=[f"research:{agent_id}"],
                        discovered_by=agent_id,
                    )
                    result = self.kg.add_entity(entity)
                    if result.id == entity.id:  # new entity
                        entities_added.append(word)

        result = {
            "entities_added": len(entities_added),
            "facts_added": len(facts_added),
            "relationships_added": len(relationships_added),
            "topic": topic,
            "agent": agent_id,
        }
        log.info("research_processed", **result)
        return result

    async def targeted_research(self, agent_id: str, entity_id: str) -> dict:
        """Deep research on a specific entity — gather more data, raise confidence."""
        entity = self.kg.get_entity(entity_id)
        if not entity:
            return {"error": "entity_not_found"}

        # In production: trigger agent to use web_search on entity name
        entity.confidence = min(1.0, entity.confidence + 0.15)
        entity.updated_at = datetime.utcnow()

        return {
            "entity": entity.name,
            "new_confidence": entity.confidence,
            "action": "targeted_research",
        }


class WorldModel:
    """Top-level world model manager — the epistemic engine."""

    def __init__(self):
        self.kg = KnowledgeGraph()
        self.research = ResearchPipeline(self.kg)

    async def query(self, query: str, min_confidence: float = 0.0) -> dict:
        """Query the world model."""
        entities = self.kg.search_entities(query, min_confidence=min_confidence)
        facts = self.kg.get_facts(topic=query, min_confidence=min_confidence)
        return {
            "query": query,
            "entities": [e.model_dump(mode="json") for e in entities[:10]],
            "facts": [f.model_dump(mode="json") for f in facts[:10]],
            "total_entities": len(entities),
            "total_facts": len(facts),
        }

    def list_entities(self, entity_type: str | None = None, min_confidence: float = 0.0, limit: int = 100) -> list[dict]:
        entities = self.kg.list_entities(entity_type=entity_type, min_confidence=min_confidence)
        return [entity.model_dump(mode="json") for entity in entities[:limit]]

    def list_facts(self, topic: str | None = None, min_confidence: float = 0.0, limit: int = 100) -> list[dict]:
        facts = self.kg.get_facts(topic=topic, min_confidence=min_confidence)
        return [fact.model_dump(mode="json") for fact in facts[:limit]]

    def get_entity_detail(self, entity_id: str, depth: int = 1) -> dict:
        entity = self.kg.get_entity(entity_id)
        if not entity:
            return {"error": "entity_not_found"}
        related_facts = [
            fact.model_dump(mode="json")
            for fact in self.kg.get_facts(min_confidence=0.0)
            if entity.name.lower() in fact.statement.lower()
        ]
        return {
            "entity": entity.model_dump(mode="json"),
            "relationships": self.kg.get_relationships(entity_id, depth=depth),
            "facts": related_facts[:25],
        }

    def upsert_entity(
        self,
        name: str,
        entity_type: str = "unknown",
        properties: dict | None = None,
        confidence: float = 0.5,
        sources: list[str] | None = None,
        discovered_by: str = "commander",
    ) -> dict:
        entity = WorldEntity(
            entity_type=entity_type,
            name=name,
            properties=properties or {},
            confidence=confidence,
            sources=sources or [],
            discovered_by=discovered_by,
        )
        return self.kg.add_entity(entity).model_dump(mode="json")

    def connect_entities(
        self,
        entity_a: str,
        entity_b: str,
        relation_type: str,
        confidence: float = 0.5,
        evidence: list[str] | None = None,
        discovered_by: str = "commander",
    ) -> dict:
        relationship = WorldRelationship(
            entity_a=entity_a,
            entity_b=entity_b,
            relation_type=relation_type,
            confidence=confidence,
            evidence=evidence or [],
            discovered_by=discovered_by,
        )
        return self.kg.add_relationship(relationship).model_dump(mode="json")

    def add_fact(
        self,
        statement: str,
        confidence: float = 0.5,
        sources: list[str] | None = None,
        agent_id: str = "commander",
    ) -> dict:
        fact = WorldFact(
            statement=statement,
            confidence=confidence,
            sources=sources or [],
            agent_id=agent_id,
        )
        return self.kg.add_fact(fact).model_dump(mode="json")

    async def expand_entity(self, entity_id: str, agent_id: str = "auto") -> dict:
        detail = self.get_entity_detail(entity_id, depth=2)
        if detail.get("error"):
            return detail
        detail["research"] = await self.research.targeted_research(agent_id, entity_id)
        detail["stats"] = self.get_stats()
        return detail

    def get_stats(self) -> dict:
        return self.kg.stats()

    def export(self) -> dict:
        return self.kg.export()
