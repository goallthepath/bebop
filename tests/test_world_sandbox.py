"""Tests for World Model and Sandbox."""

import pytest

from openguild.models import WorldEntity, WorldRelationship, WorldFact
from openguild.world.model import KnowledgeGraph, ResearchPipeline, WorldModel
from openguild.sandbox.manager import SandboxManager, SandboxInstance
from openguild.models.agent import AgentConfig, DNASeed


# ── Knowledge Graph ──

class TestKnowledgeGraph:
    def test_add_entity(self):
        kg = KnowledgeGraph()
        e = WorldEntity(entity_type="person", name="Vicious", confidence=0.7)
        result = kg.add_entity(e)
        assert result.name == "Vicious"
        assert len(kg.list_entities()) == 1

    def test_entity_dedup(self):
        kg = KnowledgeGraph()
        e1 = WorldEntity(entity_type="person", name="Vicious", confidence=0.5, sources=["s1"])
        e2 = WorldEntity(entity_type="person", name="Vicious", confidence=0.6, sources=["s2"])
        kg.add_entity(e1)
        result = kg.add_entity(e2)
        # Should merge, not create duplicate
        assert len(kg.list_entities()) == 1
        assert result.confidence > 0.5  # increased from merge
        assert len(result.sources) == 2

    def test_entity_different_types_not_merged(self):
        kg = KnowledgeGraph()
        kg.add_entity(WorldEntity(entity_type="person", name="Mars"))
        kg.add_entity(WorldEntity(entity_type="location", name="Mars"))
        assert len(kg.list_entities()) == 2

    def test_search_entities(self):
        kg = KnowledgeGraph()
        kg.add_entity(WorldEntity(entity_type="person", name="Spike Spiegel"))
        kg.add_entity(WorldEntity(entity_type="person", name="Jet Black"))
        results = kg.search_entities("spike")
        assert len(results) == 1
        assert results[0].name == "Spike Spiegel"

    def test_filter_by_confidence(self):
        kg = KnowledgeGraph()
        kg.add_entity(WorldEntity(entity_type="person", name="High Conf", confidence=0.9))
        kg.add_entity(WorldEntity(entity_type="person", name="Low Conf", confidence=0.2))
        results = kg.list_entities(min_confidence=0.5)
        assert len(results) == 1

    def test_add_relationship(self):
        kg = KnowledgeGraph()
        e1 = kg.add_entity(WorldEntity(entity_type="person", name="Spike"))
        e2 = kg.add_entity(WorldEntity(entity_type="org", name="Red Dragon"))
        rel = WorldRelationship(entity_a=e1.id, entity_b=e2.id, relation_type="enemy_of", confidence=0.8)
        kg.add_relationship(rel)
        rels = kg.get_relationships(e1.id)
        assert len(rels) == 1
        assert rels[0]["relationship"] == "enemy_of"

    def test_relationship_strengthens(self):
        kg = KnowledgeGraph()
        e1 = kg.add_entity(WorldEntity(entity_type="person", name="A"))
        e2 = kg.add_entity(WorldEntity(entity_type="person", name="B"))
        r1 = WorldRelationship(entity_a=e1.id, entity_b=e2.id, relation_type="allies", confidence=0.5, evidence=["ev1"])
        r2 = WorldRelationship(entity_a=e1.id, entity_b=e2.id, relation_type="allies", confidence=0.5, evidence=["ev2"])
        kg.add_relationship(r1)
        result = kg.add_relationship(r2)
        assert result.confidence > 0.5
        assert len(result.evidence) == 2

    def test_add_fact(self):
        kg = KnowledgeGraph()
        f = WorldFact(statement="Gate 7 shows anomalous readings", confidence=0.7)
        kg.add_fact(f)
        facts = kg.get_facts(topic="Gate 7")
        assert len(facts) == 1

    def test_contradiction_detection(self):
        kg = KnowledgeGraph()
        f1 = WorldFact(statement="Red Dragon is based on Mars", confidence=0.6)
        f2 = WorldFact(statement="Red Dragon is based on Venus", confidence=0.5)
        kg.add_fact(f1)
        kg.add_fact(f2)
        contradictions = kg.get_contradictions()
        assert len(contradictions) >= 1

    def test_stats(self):
        kg = KnowledgeGraph()
        kg.add_entity(WorldEntity(entity_type="person", name="A"))
        kg.add_entity(WorldEntity(entity_type="location", name="B"))
        kg.add_fact(WorldFact(statement="Test fact"))
        stats = kg.stats()
        assert stats["entities"] == 2
        assert stats["facts"] == 1

    def test_export(self):
        kg = KnowledgeGraph()
        kg.add_entity(WorldEntity(entity_type="person", name="Test"))
        kg.add_fact(WorldFact(statement="Test fact"))
        export = kg.export()
        assert len(export["entities"]) == 1
        assert len(export["facts"]) == 1


class TestResearchPipeline:
    @pytest.mark.asyncio
    async def test_process_research(self):
        kg = KnowledgeGraph()
        pipeline = ResearchPipeline(kg)
        raw_data = """
        Vicious is the leader of Red Dragon Syndicate.
        Red Dragon has operations across Mars and Venus.
        Gate 7 is located near the asteroid belt.
        """
        result = await pipeline.process_research("spike", "Red Dragon", raw_data)
        assert result["facts_added"] > 0
        assert result["agent"] == "spike"

    @pytest.mark.asyncio
    async def test_targeted_research(self):
        kg = KnowledgeGraph()
        pipeline = ResearchPipeline(kg)
        e = kg.add_entity(WorldEntity(entity_type="person", name="Target", confidence=0.4))
        result = await pipeline.targeted_research("ein", e.id)
        assert result["new_confidence"] > 0.4

    @pytest.mark.asyncio
    async def test_targeted_research_not_found(self):
        kg = KnowledgeGraph()
        pipeline = ResearchPipeline(kg)
        result = await pipeline.targeted_research("ein", "nonexistent")
        assert "error" in result


class TestWorldModel:
    @pytest.mark.asyncio
    async def test_query(self):
        wm = WorldModel()
        wm.kg.add_entity(WorldEntity(entity_type="person", name="Spike", confidence=0.9))
        wm.kg.add_fact(WorldFact(statement="Spike is a bounty hunter", confidence=0.8))
        result = await wm.query("Spike")
        assert result["total_entities"] >= 1
        assert result["total_facts"] >= 1

    def test_get_stats(self):
        wm = WorldModel()
        wm.kg.add_entity(WorldEntity(entity_type="location", name="Gate 7"))
        stats = wm.get_stats()
        assert stats["entities"] == 1


# ── Sandbox ──

class TestSandboxInstance:
    def test_create(self):
        sb = SandboxInstance("test", "redis://localhost:6379/0", ttl=3600)
        assert sb.id == "test"
        assert sb.active is True
        assert not sb.is_expired

    def test_add_log(self):
        sb = SandboxInstance("test", "redis://localhost:6379/0", ttl=3600)
        sb.add_log("sandbox", "Initialized")
        assert len(sb.log) == 1
        assert sb.log[0]["source"] == "sandbox"

    def test_to_dict(self):
        sb = SandboxInstance("test", "redis://localhost:6379/0", ttl=3600)
        d = sb.to_dict()
        assert d["id"] == "test"
        assert d["active"] is True
        assert "expires_at" in d


class TestSandboxManager:
    def test_create_shadow(self):
        sm = SandboxManager()
        config = AgentConfig(name="Spike", dna=DNASeed(personality="Direct"), tools=["exec"])
        shadow = sm._create_shadow(config)
        assert shadow.id.startswith("shadow_")
        assert shadow.name == "Spike"
        assert shadow.dna.personality == "Direct"
        assert shadow.evolution.total_interactions == 0

    @pytest.mark.asyncio
    async def test_exec_in_sandbox_not_found(self):
        sm = SandboxManager()
        result = await sm.exec_in_sandbox("nonexistent", "agent", "command")
        assert result["error"] == "sandbox_not_found"
