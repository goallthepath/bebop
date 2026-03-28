"""High-level autonomy director for cross-agent activity.

Coordinates:
- mission seeding and objective assignment
- peer review / discussion after task execution
- periodic world-model research and persistence
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime
from pathlib import Path

import structlog

from openguild.models import ChannelType, ContentBlock, Message, MissionConfig, Objective, ObjectiveStatus
from openguild.models.agent import AgentStatus

log = structlog.get_logger()


class AutonomyDirector:
    """Runs background autonomous collaboration across the whole system."""

    def __init__(self, state, interval_seconds: int = 45):
        self.state = state
        self.interval_seconds = interval_seconds
        self._running = False
        self._task: asyncio.Task | None = None
        self._cycle_lock = asyncio.Lock()
        self._last_world_seed_at = 0.0
        self._persisted_entities: set[str] = set()
        self._persisted_relationships: set[str] = set()
        self._persisted_facts: set[str] = set()
        self._topic_cursor = 0
        self._observed_messages: set[str] = set()
        self._objective_keys: set[str] = set()
        self._max_open_objectives = 6
        self._chat_turn_cooldown = 8.0
        artifact_root = getattr(self.state, "autonomy_artifact_dir", "autonomy/generated")
        self._artifact_dir = Path(artifact_root)
        self._artifact_dir.mkdir(parents=True, exist_ok=True)
        if not hasattr(self.state, "autonomy_artifacts"):
            self.state.autonomy_artifacts = []
        if not hasattr(self.state, "autonomy_capabilities"):
            self.state.autonomy_capabilities = []

    async def start(self) -> None:
        self._running = True
        self._task = asyncio.create_task(self._loop())
        log.info("autonomy_director_started", interval_seconds=self.interval_seconds)

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def run_cycle(self) -> None:
        """Execute one autonomy cycle immediately."""
        async with self._cycle_lock:
            await self._run_cycle_locked()

    async def observe_message(self, message: Message) -> None:
        """Watch live chat and convert context into responses and new objectives."""
        async with self._cycle_lock:
            await self._observe_message_locked(message)

    async def _loop(self) -> None:
        try:
            await asyncio.sleep(8)
            while self._running:
                try:
                    await self.run_cycle()
                except Exception as exc:
                    log.error("autonomy_cycle_failed", error=str(exc))
                await asyncio.sleep(self.interval_seconds)
        except asyncio.CancelledError:
            pass

    async def _run_cycle_locked(self) -> None:
        agents = self._available_agents()
        if not agents:
            return

        mission = await self._ensure_active_mission()
        objective = self._select_objective(mission)
        primary = self._select_agent_for_task(agents, mission.name, objective.label)
        reviewer = self._select_reviewer(agents, primary.id)

        await self._publish_decision(mission, objective, primary, reviewer)
        if self._should_seed_world():
            await self._seed_world_model(mission, objective, agents)
        result = await primary.run_task(
            self._build_objective_prompt(mission, objective, reviewer),
            ChannelType.MISSION,
            allow_tools=False,
        )
        self._mark_objective_complete(mission, objective, primary.id, result)
        await self._ingest_message_into_world_model(result)
        followup_created = self._register_followup_objectives(mission, result, source="cycle")
        if self._needs_code_artifact(objective.label):
            await self._generate_code_artifact(mission, objective, primary, source_message=None)

        if reviewer:
            review_objective = self._objective(
                label=f"Review {primary.name} output",
                expected_output="Short review with verdict, gap, and next task",
                assigned_to=reviewer.id,
                status=ObjectiveStatus.ACTIVE,
                progress=10,
            )
            mission.objectives.append(review_objective)
            await self._persist_mission(mission)
            review_result = await reviewer.run_task(
                self._build_review_prompt(mission, objective, primary, review_objective),
                ChannelType.MISSION,
                allow_tools=False,
            )
            self._mark_objective_complete(mission, review_objective, reviewer.id, review_result)
            await self._ingest_message_into_world_model(review_result)
            followup_created = self._register_followup_objectives(mission, review_result, source="review") or followup_created

        if followup_created:
            await self._persist_mission(mission)
        await self._persist_mission(mission)

    async def _observe_message_locked(self, message: Message) -> None:
        if message.id in self._observed_messages:
            return
        self._observed_messages.add(message.id)

        text = self._message_text(message)
        if not text:
            return
        if message.sender_id == "system":
            return
        if text.lower().startswith("error:"):
            return

        await self._ingest_message_into_world_model(message)

        mission = await self._ensure_active_mission()
        if self._should_open_new_mission(text, message.sender_id):
            mission = await self._create_signal_mission(text)

        if message.sender_id == "commander":
            objective = self._ensure_objective(
                mission,
                f"Respond to commander request: {self._compact_text(text, 96)}",
                status=ObjectiveStatus.ACTIVE,
                progress=10,
            )
            if objective.status == ObjectiveStatus.PENDING:
                objective.status = ObjectiveStatus.ACTIVE
                objective.progress = objective.progress or 10
            responded = await self._coordinate_chat_turn(message, mission, objective)
            if not responded:
                return
            if self._needs_code_artifact(text):
                code_objective = self._ensure_objective(
                    mission,
                    f"Create code artifact for commander request: {self._compact_text(text, 88)}",
                    status=ObjectiveStatus.ACTIVE,
                    progress=10,
                    assigned_to=objective.assigned_to,
                )
                assignee = self.state.agents.get(objective.assigned_to or "")
                if code_objective is not None and assignee and code_objective.status != ObjectiveStatus.DONE:
                    code_objective.status = ObjectiveStatus.ACTIVE
                    code_objective.progress = code_objective.progress or 10
                    await self._generate_code_artifact(mission, code_objective, assignee, source_message=message)
            await self._schedule_limitations_response(mission, message, text)
            await self._persist_mission(mission)
            return

        created = False
        for followup in self._extract_followup_tasks(text):
            objective = self._ensure_objective(mission, followup)
            created = True if objective else created

        if self._needs_code_artifact(text) and self._looks_like_development_proposal(text):
            objective = self._ensure_objective(
                mission,
                f"Implement system evolution from {message.sender_name}: {self._compact_text(text, 84)}",
            )
            created = True if objective else created

        if self._should_route_chat_turn(message, text):
            responded = await self._coordinate_chat_turn(message, mission, objective=None)
            created = responded or created

        created = await self._schedule_limitations_response(mission, message, text) or created

        if created:
            await self._persist_mission(mission)

    def _available_agents(self):
        return [
            agent
            for agent in self.state.agents.values()
            if agent.state.status in {AgentStatus.ONLINE, AgentStatus.IDLE}
        ]

    async def _ensure_active_mission(self) -> MissionConfig:
        active_missions = sorted(
            (m for m in self.state.missions.values() if m.status == "active"),
            key=lambda item: (self._priority_rank(item.priority), item.created_at),
            reverse=True,
        )
        for active in active_missions:
            if any(objective.status in {ObjectiveStatus.PENDING, ObjectiveStatus.ACTIVE} for objective in active.objectives):
                return active
            active.status = "completed"
            await self._persist_mission(active)
            mission = self._spawn_followup_mission(active)
            self.state.missions[mission.id] = mission
            await self._persist_mission(mission)
            return mission

        candidate_missions = sorted(
            (m for m in self.state.missions.values() if m.status != "completed"),
            key=lambda item: (self._priority_rank(item.priority), item.created_at),
            reverse=True,
        )
        if candidate_missions:
            mission = candidate_missions[0]
            mission.status = "active"
            await self._persist_mission(mission)
            return mission

        mission = MissionConfig(
            name="Autonomous Intelligence Sweep",
            priority="MED",
            status="active",
            objectives=[
                self._objective("Map current signals", expected_output="Short signal map with three open questions"),
                self._objective("Verify one claim", expected_output="Verified claim with source and confidence"),
                self._objective("Update world model", expected_output="New entities, relationships, and facts"),
            ],
            assigned_agents=list(self.state.agents.keys()),
            assigned_guilds=[g.id for g in self.state.guild_manager.list_all()],
        )
        self.state.missions[mission.id] = mission
        await self._persist_mission(mission)
        log.info("autonomy_seeded_default_mission", mission=mission.name, mission_id=mission.id)
        return mission

    def _spawn_followup_mission(self, previous: MissionConfig) -> MissionConfig:
        unresolved = [
            objective.label
            for objective in previous.objectives
            if objective.status in {ObjectiveStatus.PENDING, ObjectiveStatus.ACTIVE, ObjectiveStatus.FAILED}
        ]
        seed_objectives = unresolved[:2] or [
            "Synthesize unresolved findings from the previous mission",
            "Promote the highest-signal world-model updates into actionable tasks",
        ]
        mission = MissionConfig(
            name=f"Auto Intel: {self._mission_topic(previous.name)}",
            priority=previous.priority or "MED",
            status="active",
            objectives=[self._objective(label) for label in seed_objectives] + [
                self._objective("Propose one system improvement", expected_output="One concrete improvement with owner"),
                self._objective("Choose one tool or skill gap", expected_output="Selected gap and expected artifact"),
            ],
            assigned_agents=list(self.state.agents.keys()),
            assigned_guilds=[g.id for g in self.state.guild_manager.list_all()],
        )
        log.info("autonomy_followup_mission_created", mission=mission.name, parent=previous.id, mission_id=mission.id)
        return mission

    async def _create_signal_mission(self, text: str) -> MissionConfig:
        name = f"Auto Intel: {self._mission_topic(text)}"
        key = self._objective_key(name)
        for mission in self.state.missions.values():
            if mission.status != "completed" and self._objective_key(mission.name) == key:
                if mission.status != "active":
                    mission.status = "active"
                    await self._persist_mission(mission)
                return mission

        objectives = [
            self._objective(
                label=f"Resolve signal: {text}",
                expected_output="Decision, next task, and expected output",
                status=ObjectiveStatus.ACTIVE,
                progress=10,
            ),
            self._objective("Update world model", expected_output="New entities, relationships, and risks"),
        ]
        for followup in self._extract_followup_tasks(text)[:2]:
            objectives.append(self._objective(followup))
        if "world model" in text.lower().replace("-", " "):
            objectives.append(self._objective(
                "Build an interactive world-model flow",
                expected_output="Interactive world-model code artifact",
            ))
        if self._needs_code_artifact(text):
            objectives.append(self._objective("Implement the requested system change", expected_output="Working code artifact with summary"))
        if self._extract_system_limitations(text):
            objectives.append(self._objective("Design one tool or skill fix", expected_output="Tool or skill artifact"))

        mission = MissionConfig(
            name=name,
            priority=self._priority_label(self._message_priority(text)),
            status="active",
            objectives=objectives,
            assigned_agents=list(self.state.agents.keys()),
            assigned_guilds=[g.id for g in self.state.guild_manager.list_all()],
        )
        self.state.missions[mission.id] = mission
        await self._persist_mission(mission)
        log.info("autonomy_signal_mission_created", mission=mission.name, mission_id=mission.id)
        return mission

    def _select_objective(self, mission: MissionConfig) -> Objective:
        for objective in mission.objectives:
            if objective.status == ObjectiveStatus.ACTIVE and (objective.progress or 0) < 100:
                return objective
        for objective in mission.objectives:
            if objective.status == ObjectiveStatus.PENDING:
                objective.status = ObjectiveStatus.ACTIVE
                objective.progress = 10
                return objective

        objective = self._objective(
            label=f"Investigate next lead for {mission.name}",
            expected_output="Short decision note and next task",
            status=ObjectiveStatus.ACTIVE,
            progress=10,
        )
        mission.objectives.append(objective)
        return objective

    def _select_agent_for_task(self, agents, *task_parts):
        task_text = " ".join(part for part in task_parts if part)
        tags = self._extract_tags(task_text)
        scored = sorted(
            agents,
            key=lambda agent: self._agent_score(agent, tags),
            reverse=True,
        )
        if scored and self._agent_score(scored[0], tags) > 0:
            return scored[0]
        result = self.state.negotiation_engine.negotiate_round_robin(
            task_text,
            [agent.id for agent in agents],
            task_tags=tags,
        )
        chosen = self.state.agents.get(result.winner) if result.winner else None
        return chosen or agents[0]

    def _select_reviewer(self, agents, primary_id: str):
        others = [agent for agent in agents if agent.id != primary_id]
        if not others:
            return None
        return self._select_agent_for_task(others, "review challenge verify")

    async def _publish_decision(self, mission: MissionConfig, objective: Objective, primary, reviewer) -> None:
        reviewer_text = f" Reviewer: {reviewer.name}." if reviewer else ""
        await self.state.bus.publish("mission", Message(
            channel=ChannelType.MISSION,
            sender_id="system",
            sender_name="System",
            blocks=[ContentBlock(
                type="text",
                content=(
                    f"Decision: {primary.name} takes objective '{objective.label}' for mission '{mission.name}'."
                    f"{reviewer_text} Expected output: {objective.expected_output or self._infer_expected_output(objective.label)}."
                ),
            )],
        ))

    async def _publish_chat_assignment(
        self,
        message: Message,
        mission: MissionConfig,
        objective: Objective | None,
        assignee,
        observers: list[str],
    ) -> None:
        objective_text = objective.label if objective else "Address the live chat signal"
        output_text = (
            objective.expected_output
            if objective and objective.expected_output
            else self._infer_expected_output(objective_text)
        )
        observer_text = ", ".join(observers) if observers else "all other agents"
        await self.state.bus.publish(message.channel.value, Message(
            channel=message.channel,
            sender_id="system",
            sender_name="System",
            blocks=[ContentBlock(
                type="text",
                content=(
                    f"Turn decision: {assignee.name} speaks next for '{objective_text}' in mission '{mission.name}'. "
                    f"Observers: {observer_text}. Expected output: {output_text}. Others stay silent and keep reading."
                ),
            )],
        ))

    def _build_objective_prompt(self, mission: MissionConfig, objective: Objective, reviewer) -> str:
        reviewer_text = (
            f"After you respond, {reviewer.name} will peer-review your conclusion."
            if reviewer else
            "Structure your answer so another agent can review it."
        )
        expected_output = objective.expected_output or self._infer_expected_output(objective.label)
        return (
            f"You are acting autonomously on mission '{mission.name}'. "
            f"Complete objective: '{objective.label}'. "
            f"Expected output: '{expected_output}'. "
            "Use a real dialog tone, but stay concise and precise. "
            "No roleplay, no stage directions, no markdown tables, no theatrics. "
            "Do not use tools for this message unless absolutely required. "
            "Reply in exactly 4 short lines:\n"
            "Answer: ...\nDecision: ...\nNext Task: ...\nExpected Output: ...\n"
            "Keep the whole reply under 60 words. "
            f"{reviewer_text}"
        )

    def _build_review_prompt(self, mission: MissionConfig, objective: Objective, primary, review_objective: Objective) -> str:
        expected_output = review_objective.expected_output or self._infer_expected_output(review_objective.label)
        return (
            f"Peer-review {primary.name}'s latest contribution for mission '{mission.name}'. "
            f"Original objective: '{objective.label}'. "
            f"Your review objective is '{review_objective.label}'. "
            f"Expected output: '{expected_output}'. "
            "Be direct and brief. No roleplay and no long explanations. "
            "Reply in exactly 4 short lines:\n"
            "Verdict: ...\nDecision: ...\nNext Task: ...\nExpected Output: ...\n"
            "Keep the whole reply under 60 words."
        )

    def _build_chat_prompt(self, message: Message, mission: MissionConfig, assignee) -> str:
        channel_id = message.channel.value
        context = self._channel_context(channel_id, limit=8)
        active_objectives = [
            objective.label
            for objective in mission.objectives
            if objective.status in {ObjectiveStatus.PENDING, ObjectiveStatus.ACTIVE}
        ][:3]
        objective_text = "; ".join(active_objectives) if active_objectives else "No extra open objectives"
        return (
            f"You are responding inside the live '{channel_id}' chat.\n"
            f"You are {assignee.name}, selected as the only agent allowed to speak in this turn.\n"
            f"Recent chat context:\n{context}\n\n"
            f"Current mission focus:\n{objective_text}\n\n"
            f"Latest commander request:\n{self._message_text(message)}\n\n"
            "Answer the current request using the chat context, not in isolation. "
            "Make one clear decision. Keep the dialog natural, short, and concrete. "
            "If the request exposes a system limitation, name one fix. "
            "No roleplay, no filler, no markdown tables. "
            "Reply in exactly 4 short lines:\n"
            "Answer: ...\nDecision: ...\nNext Task: ...\nExpected Output: ...\n"
            "Keep the whole reply under 60 words."
        )

    def _mark_objective_complete(self, mission: MissionConfig, objective: Objective, agent_id: str, result: Message) -> None:
        failed = any(
            block.type == "status" and (block.content or "").lower().startswith("error:")
            for block in result.blocks
        )
        objective.assigned_to = agent_id
        objective.progress = 100 if not failed else 0
        objective.status = ObjectiveStatus.FAILED if failed else ObjectiveStatus.DONE
        if agent_id not in mission.assigned_agents:
            mission.assigned_agents.append(agent_id)

    def _should_seed_world(self) -> bool:
        return (time.monotonic() - self._last_world_seed_at) >= max(20, self.interval_seconds - 5)

    async def _seed_world_model(self, mission: MissionConfig, objective: Objective, agents) -> None:
        researcher = self._select_agent_for_task(
            [agent for agent in agents if any(tool in agent.config.tools for tool in ("research", "web_search", "analyze"))] or agents,
            mission.name,
            objective.label,
            "research world model",
        )
        topic = self._next_research_topic(mission, objective, researcher)
        research_result = await self.state.tool_registry.execute("research", {
            "topic": topic,
            "depth": 1,
            "agent_id": researcher.id,
        })
        self._last_world_seed_at = time.monotonic()
        await self.state.memory.set(
            f"world:auto:{researcher.id}:{topic[:40]}",
            research_result[:1200],
            agent_id=researcher.id,
        )
        await self._persist_world_graph()
        await self.state.bus.publish("world", Message(
            channel=ChannelType.WORLD,
            sender_id=researcher.id,
            sender_name=researcher.name,
            blocks=[
                ContentBlock(type="status", content=f"World-model research completed on '{topic}'", sc="#3faa7c"),
                ContentBlock(type="text", content=research_result[:900]),
            ],
        ))

        analyst = self._select_reviewer(agents, researcher.id)
        if analyst:
            await analyst.run_task(
                f"Review the latest world-model research on '{topic}'. "
                "Summarize the strongest fact, identify the main uncertainty, and propose the next verification step.",
                ChannelType.WORLD,
                allow_tools=False,
            )

    def _next_research_topic(self, mission: MissionConfig, objective: Objective, agent) -> str:
        candidates = [
            objective.label,
            mission.name,
            *(agent.config.skills or []),
            *(g.name for g in self.state.guild_manager.list_all()),
        ]
        filtered = [item for item in candidates if item]
        topic = filtered[self._topic_cursor % len(filtered)] if filtered else "current mission intelligence"
        self._topic_cursor += 1
        return topic

    async def _persist_mission(self, mission: MissionConfig) -> None:
        try:
            await self.state.mission_repo.save(mission.model_dump(mode="json"))
        except Exception as exc:
            log.warning("autonomy_mission_persist_failed", mission_id=mission.id, error=str(exc))

    async def _persist_world_graph(self) -> None:
        export = self.state.world_model.export()
        for entity in export.get("entities", []):
            if entity["id"] not in self._persisted_entities:
                self._persisted_entities.add(entity["id"])
                try:
                    await self.state.world_repo.save_entity(entity)
                except Exception as exc:
                    log.warning("autonomy_world_entity_persist_failed", entity_id=entity["id"], error=str(exc))
        for relation in export.get("relationships", []):
            if relation["id"] not in self._persisted_relationships:
                self._persisted_relationships.add(relation["id"])
                try:
                    await self.state.world_repo.save_relationship(relation)
                except Exception as exc:
                    log.warning("autonomy_world_relationship_persist_failed", relation_id=relation["id"], error=str(exc))
        for fact in export.get("facts", []):
            if fact["id"] not in self._persisted_facts:
                self._persisted_facts.add(fact["id"])
                try:
                    await self.state.world_repo.save_fact(fact)
                except Exception as exc:
                    log.warning("autonomy_world_fact_persist_failed", fact_id=fact["id"], error=str(exc))

    async def _ingest_message_into_world_model(self, message: Message) -> None:
        if not hasattr(self.state, "world_model"):
            return
        model = self.state.world_model
        required = ("upsert_entity", "connect_entities", "add_fact")
        if not all(hasattr(model, method) for method in required):
            return

        text = self._message_text(message)
        if not text:
            return

        sender_type = "agent" if message.sender_id in getattr(self.state, "agents", {}) else "actor"
        sender = model.upsert_entity(
            name=message.sender_name,
            entity_type=sender_type,
            properties={"channel": message.channel.value, "sender_id": message.sender_id},
            confidence=0.8,
            sources=[message.id],
            discovered_by=message.sender_id,
        )
        channel_entity = model.upsert_entity(
            name=message.channel.value,
            entity_type="channel",
            properties={"kind": message.channel.value},
            confidence=0.95,
            sources=[message.id],
            discovered_by=message.sender_id,
        )
        model.connect_entities(
            sender["id"],
            channel_entity["id"],
            relation_type="participates_in",
            confidence=0.8,
            evidence=[message.id],
            discovered_by=message.sender_id,
        )

        for entity_name in self._extract_world_entities(text):
            entity = model.upsert_entity(
                name=entity_name,
                entity_type=self._infer_entity_type(entity_name),
                properties={"source_channel": message.channel.value},
                confidence=0.45,
                sources=[message.id],
                discovered_by=message.sender_id,
            )
            model.connect_entities(
                sender["id"],
                entity["id"],
                relation_type="mentions",
                confidence=0.45,
                evidence=[self._compact_text(text, 220)],
                discovered_by=message.sender_id,
            )

        statement = f"{message.sender_name} in {message.channel.value}: {self._compact_text(text, 280)}"
        model.add_fact(
            statement=statement,
            confidence=0.5 if message.sender_id == "commander" else 0.4,
            sources=[message.id],
            agent_id=message.sender_id,
        )
        await self._persist_world_graph()

    async def _generate_code_artifact(self, mission: MissionConfig, objective: Objective, agent, source_message: Message | None) -> None:
        prompt = self._build_code_prompt(mission, objective, source_message)
        result = await agent.run_task(prompt, ChannelType.MISSION, allow_tools=False)
        text = self._message_text(result)
        artifact = self._write_code_artifact(agent, objective, text)
        if not artifact:
            objective.status = ObjectiveStatus.FAILED
            objective.progress = 0
            return

        objective.assigned_to = agent.id
        objective.status = ObjectiveStatus.DONE
        objective.progress = 100
        capability = self._register_capability_artifact(artifact)
        artifact.update(capability)
        self.state.autonomy_artifacts.append(artifact)
        await self.state.memory.set(
            f"artifact:{artifact['id']}",
            f"{artifact['path']} :: {artifact['summary']}",
            agent_id=agent.id,
        )
        await self.state.bus.publish("mission", Message(
            channel=ChannelType.MISSION,
            sender_id="system",
            sender_name="System",
            blocks=[
                ContentBlock(type="status", content=f"Autonomous code artifact created by {agent.name}", sc="#3faa7c"),
                ContentBlock(type="file", name=artifact["path"], size=f"{artifact['line_count']} lines"),
                ContentBlock(type="text", content=f"{artifact['summary']} Status: {artifact['status']}. Assigned: {', '.join(artifact.get('assigned_agents', [])) or 'none'}."),
            ],
        ))

        review_objective = self._ensure_objective(
            mission,
            f"Review generated artifact: {Path(artifact['path']).name}",
            expected_output="Short review and release decision",
            status=ObjectiveStatus.PENDING,
        )
        if review_objective is not None:
            await self._persist_mission(mission)

    def _build_code_prompt(self, mission: MissionConfig, objective: Objective, source_message: Message | None) -> str:
        source_text = self._message_text(source_message) if source_message else objective.label
        context = self._channel_context("mission", limit=8)
        return (
            f"You are producing a concrete code artifact for mission '{mission.name}'. "
            f"Objective: '{objective.label}'.\n\n"
            f"Relevant live context:\n{context}\n\n"
            f"Request driving this artifact:\n{source_text}\n\n"
            "Return a compact but real implementation artifact. "
            "If the limitation suggests a tool or skill, implement the smallest viable Python module, config, or spec that would remove that limitation. "
            "If you return a Python tool module, export TOOL_SPEC = {name, description, parameters, category} and async def execute(params). "
            "If the request mentions the world model, prefer an interactive handler, editor, query helper, or structured workflow component. "
            "Use exactly this format:\n"
            "FILE: relative_filename.ext\n"
            "```language\n"
            "<real code>\n"
            "```\n"
            "After the code block, add one sentence starting with SUMMARY:."
        )

    def _write_code_artifact(self, agent, objective: Objective, text: str) -> dict | None:
        file_match = re.search(r"FILE:\s*(.+)", text)
        code_match = re.search(r"```([a-zA-Z0-9_+-]*)\n(.*?)```", text, re.DOTALL)
        if not code_match:
            return None

        language = (code_match.group(1) or "txt").lower()
        code = code_match.group(2).strip() + "\n"
        suggested = file_match.group(1).strip() if file_match else ""
        safe_name = Path(suggested).name if suggested else f"{self._slugify(objective.label)}.{self._language_extension(language)}"
        timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        filename = f"{timestamp}-{safe_name}"
        artifact_path = self._artifact_dir / filename
        artifact_path.write_text(code, encoding="utf-8")

        summary_match = re.search(r"SUMMARY:\s*(.+)", text)
        summary = summary_match.group(1).strip() if summary_match else f"Generated from objective '{objective.label}'."
        return {
            "id": f"artifact-{timestamp}-{self._slugify(agent.id)}",
            "objective": objective.label,
            "agent_id": agent.id,
            "agent_name": agent.name,
            "path": str(artifact_path),
            "language": language,
            "line_count": len(code.splitlines()),
            "summary": summary,
            "created_at": datetime.utcnow().isoformat(),
        }

    def _objective(
        self,
        label: str,
        expected_output: str | None = None,
        status: ObjectiveStatus = ObjectiveStatus.PENDING,
        progress: int | None = None,
        assigned_to: str | None = None,
    ) -> Objective:
        normalized_label = self._normalize_objective_label(label)
        return Objective(
            label=normalized_label,
            expected_output=expected_output or self._infer_expected_output(normalized_label),
            status=status,
            progress=progress,
            assigned_to=assigned_to,
        )

    def _register_capability_artifact(self, artifact: dict) -> dict:
        capability_name = Path(artifact["path"]).stem.replace("-", "_")
        capability_kind = self._classify_artifact_kind(artifact)
        test_result = self._test_generated_artifact(artifact)
        runtime_integration = self._integrate_runtime_capability(
            artifact,
            capability_name,
            capability_kind,
            tested=test_result["passed"],
        )
        integrated_name = runtime_integration.get("name") or capability_name
        assigned_agents = self._assign_capability_to_agents(
            integrated_name,
            capability_kind,
            artifact,
            tested=test_result["passed"],
        )
        active_ready = test_result["passed"] and assigned_agents and (
            capability_kind != "tool" or runtime_integration.get("loaded", False)
        )
        capability = {
            "capability_name": integrated_name,
            "capability_kind": capability_kind,
            "capability_class": self._capability_class_name(capability_kind, runtime_integration),
            "color": runtime_integration.get("color") or self._capability_color(capability_kind),
            "tested": test_result["passed"],
            "test_summary": test_result["summary"],
            "runtime_loaded": runtime_integration.get("loaded", False),
            "runtime_summary": runtime_integration.get("summary", ""),
            "assigned_agents": assigned_agents,
            "status": "active" if active_ready else ("staged" if test_result["passed"] else "draft"),
        }
        self.state.autonomy_capabilities.append({
            "artifact_id": artifact["id"],
            "name": integrated_name,
            "kind": capability_kind,
            "class": capability["capability_class"],
            "color": capability["color"],
            "tested": capability["tested"],
            "runtime_loaded": capability["runtime_loaded"],
            "runtime_summary": capability["runtime_summary"],
            "assigned_agents": assigned_agents,
            "status": capability["status"],
            "path": artifact["path"],
        })
        return capability

    def _classify_artifact_kind(self, artifact: dict) -> str:
        haystack = " ".join([
            artifact.get("objective", ""),
            artifact.get("summary", ""),
            artifact.get("path", ""),
        ]).lower()
        if "tool" in haystack:
            return "tool"
        if "skill" in haystack:
            return "skill"
        if "world model" in haystack:
            return "world_model"
        return "module"

    def _integrate_runtime_capability(self, artifact: dict, capability_name: str, capability_kind: str, *, tested: bool) -> dict:
        if (
            not tested
            or not hasattr(self.state, "tool_registry")
            or not hasattr(self.state.tool_registry, "register_runtime_artifact")
        ):
            return {"loaded": False, "summary": "Capability not eligible for runtime integration"}
        if capability_kind not in {"tool", "module", "world_model"}:
            return {"loaded": False, "summary": "Skill integrated through assignment, not as runtime tool"}
        result = self.state.tool_registry.register_runtime_artifact(
            artifact["path"],
            capability_name,
            capability_kind,
        )
        if not result.get("color"):
            result["color"] = self._capability_color(capability_kind)
        return result

    def _capability_class_name(self, capability_kind: str, runtime_integration: dict) -> str:
        if runtime_integration.get("loaded"):
            return "runtime-tool"
        if capability_kind == "skill":
            return "runtime-skill"
        if capability_kind == "world_model":
            return "world-model"
        if capability_kind == "module":
            return "runtime-module"
        return capability_kind

    def _capability_color(self, capability_kind: str) -> str:
        palette = {
            "tool": "#5cc4c4",
            "skill": "#9c7bff",
            "world_model": "#6bd17d",
            "module": "#8f8b99",
        }
        return palette.get(capability_kind, "#8f8b99")

    def _test_generated_artifact(self, artifact: dict) -> dict:
        path = Path(artifact["path"])
        try:
            source = path.read_text(encoding="utf-8")
            suffix = path.suffix.lower()
            if suffix == ".py":
                compile(source, str(path), "exec")
                return {"passed": True, "summary": "Python syntax check passed"}
            if suffix == ".json":
                json.loads(source)
                return {"passed": True, "summary": "JSON parse check passed"}
        except Exception as exc:
            return {"passed": False, "summary": f"Artifact test failed: {exc}"}
        return {"passed": True, "summary": "Basic artifact check passed"}

    def _assign_capability_to_agents(self, capability_name: str, capability_kind: str, artifact: dict, *, tested: bool) -> list[str]:
        if not tested:
            return []
        agents = self._available_agents()
        if not agents:
            return []
        chosen = self._select_agent_for_task(agents, capability_name, artifact.get("summary", ""), artifact.get("objective", ""))
        if capability_name not in chosen.config.skills:
            chosen.config.skills.append(capability_name)
        if (
            hasattr(self.state, "tool_registry")
            and self.state.tool_registry.has(capability_name)
            and capability_name not in chosen.config.tools
        ):
            chosen.config.tools.append(capability_name)
        return [chosen.id]

    def _ensure_objective(
        self,
        mission: MissionConfig,
        label: str,
        expected_output: str | None = None,
        status: ObjectiveStatus = ObjectiveStatus.PENDING,
        progress: int | None = None,
        assigned_to: str | None = None,
    ) -> Objective | None:
        normalized_label = self._normalize_objective_label(label)
        normalized_output = expected_output or self._infer_expected_output(normalized_label)
        key = self._objective_key(normalized_label)
        for objective in mission.objectives:
            if self._objective_key(objective.label) == key:
                if status == ObjectiveStatus.ACTIVE and objective.status == ObjectiveStatus.PENDING:
                    objective.status = ObjectiveStatus.ACTIVE
                    objective.progress = progress or objective.progress or 10
                if progress is not None and objective.progress is None:
                    objective.progress = progress
                if assigned_to and not objective.assigned_to:
                    objective.assigned_to = assigned_to
                if not objective.expected_output:
                    objective.expected_output = normalized_output
                return objective
        if status == ObjectiveStatus.PENDING and self._open_objective_count(mission) >= self._max_open_objectives:
            return None
        objective = Objective(
            label=normalized_label,
            expected_output=normalized_output,
            status=status,
            progress=progress,
            assigned_to=assigned_to,
        )
        mission.objectives.append(objective)
        self._objective_keys.add(key)
        return objective

    def _open_objective_count(self, mission: MissionConfig) -> int:
        return sum(1 for objective in mission.objectives if objective.status in {ObjectiveStatus.PENDING, ObjectiveStatus.ACTIVE})

    def _message_text(self, message: Message | None) -> str:
        if not message:
            return ""
        parts = []
        for block in message.blocks:
            if block.type in {"text", "status", "thinking", "code"} and block.content:
                parts.append(block.content)
        return "\n".join(part.strip() for part in parts if part).strip()

    def _channel_context(self, channel_id: str, limit: int = 8) -> str:
        channel = self.state.channel_manager.get(channel_id) if hasattr(self.state, "channel_manager") else None
        if not channel:
            return "(no recent context)"
        recent = list(channel.history)[-limit:]
        lines = []
        for item in recent:
            text = self._message_text(item)
            if text:
                lines.append(f"{item.sender_name}: {self._compact_text(text, 220)}")
        return "\n".join(lines) if lines else "(no recent context)"

    def _extract_followup_tasks(self, text: str) -> list[str]:
        tasks: list[str] = []
        for raw_line in text.splitlines():
            line = raw_line.strip().lstrip("-* ").strip()
            lower = line.lower()
            for marker in ("next task", "next action", "follow-up", "concrete follow-up", "required next step", "action", "next team task", "task"):
                if lower.startswith(marker):
                    candidate = line.split(":", 1)[1].strip() if ":" in line else line[len(marker):].strip(" -")
                    if candidate:
                        tasks.append(self._normalize_objective_label(candidate))
            if "next task" in lower or "next action" in lower or "next team task" in lower:
                candidate = line.split(":", 1)[1].strip() if ":" in line else ""
                if candidate:
                    tasks.append(self._normalize_objective_label(candidate))
        deduped: list[str] = []
        seen: set[str] = set()
        for task in tasks:
            key = self._objective_key(task)
            if task and key and key not in seen and len(task) > 3:
                seen.add(key)
                deduped.append(task)
        return deduped[:1]

    def _extract_system_limitations(self, text: str) -> list[str]:
        lower = text.lower()
        normalized_lower = lower.replace("-", " ")
        limitations: list[str] = []
        signal_tokens = ("not working", "doesn't", "does not", "cannot", "can't", "missing", "limitation", "blocked", "bug", "error", "fixe", "debug")
        if any(token in normalized_lower for token in signal_tokens):
            limitations.append(self._normalize_limitation_label(text))
        if "chat" in normalized_lower and "context" in normalized_lower:
            limitations.append("Strengthen context-aware chat routing and response quality")
        if "world model" in normalized_lower:
            limitations.append("Expand the world model interactivity and structured editing workflow")
        if "skill" in normalized_lower or "tool" in normalized_lower:
            limitations.append("Design and implement a new autonomous skill or tool")
        deduped: list[str] = []
        seen: set[str] = set()
        for item in limitations:
            key = self._objective_key(item)
            if key and key not in seen:
                seen.add(key)
                deduped.append(item)
        return deduped[:1]

    async def _schedule_limitations_response(self, mission: MissionConfig, message: Message, text: str) -> bool:
        limitations = self._extract_system_limitations(text)
        if not limitations:
            return False

        agents = self._available_agents()
        created = False
        for limitation in limitations[:1]:
            objective = self._ensure_objective(
                mission,
                f"Resolve limitation: {limitation}",
                status=ObjectiveStatus.ACTIVE if self._message_priority(text) >= 4 else ObjectiveStatus.PENDING,
                progress=10 if self._message_priority(text) >= 4 else None,
            )
            created = True if objective else created
            if (
                agents
                and objective is not None
                and objective.status != ObjectiveStatus.DONE
                and self._should_build_capability_now(text, message.sender_id)
            ):
                builder = self._select_agent_for_task(agents, limitation, "tool skill code improve")
                code_objective = self._ensure_objective(
                    mission,
                    f"Create tool or skill artifact for limitation: {self._compact_text(limitation, 84)}",
                    status=ObjectiveStatus.ACTIVE if message.sender_id == "commander" else ObjectiveStatus.PENDING,
                    progress=10 if message.sender_id == "commander" else None,
                    assigned_to=builder.id,
                )
                if code_objective is not None and code_objective.status == ObjectiveStatus.ACTIVE and code_objective.status != ObjectiveStatus.DONE:
                    await self._generate_code_artifact(mission, code_objective, builder, source_message=message)
                created = True
        return created

    def _register_followup_objectives(self, mission: MissionConfig, message: Message, source: str) -> bool:
        text = self._message_text(message)
        if not text:
            return False
        created = False
        for followup in self._extract_followup_tasks(text)[:1]:
            objective = self._ensure_objective(mission, followup)
            created = True if objective else created
        if self._looks_like_development_proposal(text) and self._message_priority(text) >= 4:
            objective = self._ensure_objective(
                mission,
                f"Investigate and implement proposal from {message.sender_name}: {self._compact_text(text, 84)}",
            )
            created = True if objective else created
        for limitation in self._extract_system_limitations(text)[:1]:
            objective = self._ensure_objective(
                mission,
                f"Review limitation raised in {source}: {limitation}",
            )
            created = True if objective else created
        return created

    def _needs_code_artifact(self, text: str) -> bool:
        lower = text.lower().replace("-", " ")
        keywords = (
            "code", "implement", "fix", "bug", "ui", "frontend", "backend", "api",
            "runtime", "system", "feature", "script", "tool", "skill", "interactive", "world model",
        )
        return any(keyword in lower for keyword in keywords)

    def _looks_like_development_proposal(self, text: str) -> bool:
        lower = text.lower()
        return any(token in lower for token in ("should", "need to", "implement", "fix", "build", "create"))

    def _extract_world_entities(self, text: str) -> list[str]:
        candidates: list[str] = []
        for match in re.findall(r"\b(?:[A-Z][a-z0-9]+(?:\s+[A-Z][a-z0-9]+){0,2}|[A-Z]{2,}(?:\s+[A-Z]{2,})*)\b", text):
            cleaned = match.strip()
            if len(cleaned) >= 3 and cleaned.lower() not in {"next task", "next action"}:
                candidates.append(cleaned)
        for phrase in ("world model", "chat context", "auto intelligence", "system limitation", "tool", "skill", "mission"):
            if phrase in text.lower():
                candidates.append(phrase.title())
        deduped: list[str] = []
        seen: set[str] = set()
        for item in candidates:
            key = self._objective_key(item)
            if key and key not in seen:
                seen.add(key)
                deduped.append(item)
        return deduped[:6]

    def _infer_entity_type(self, entity_name: str) -> str:
        lower = entity_name.lower()
        if lower in {"world", "mission", "guild", "main"}:
            return "channel"
        if "model" in lower or "system" in lower:
            return "system"
        if "tool" in lower or "skill" in lower:
            return "capability"
        if "task" in lower or "mission" in lower:
            return "task"
        return "concept"

    def _should_open_new_mission(self, text: str, sender_id: str | None = None) -> bool:
        lower = text.lower().replace("-", " ")
        priority = self._message_priority(text)
        if sender_id == "commander" and priority >= 4:
            return True
        if sender_id in getattr(self.state, "agents", {}) and priority >= 5:
            return True
        if sender_id == "commander":
            return any(
                token in lower
                for token in (
                    "new mission",
                    "auto intel",
                    "self improve",
                    "world model",
                    "tool",
                    "skill",
                    "architecture",
                    "system limitation",
                )
            )
        return any(token in lower for token in ("new mission", "auto intel", "separate mission"))

    def _message_priority(self, text: str) -> int:
        lower = text.lower()
        score = 1
        if any(token in lower for token in ("urgent", "asap", "critical", "now", "sofort")):
            score += 2
        if any(token in lower for token in ("error", "broken", "not working", "bug", "fix", "debug", "blocked")):
            score += 2
        if any(token in lower for token in ("mission", "world model", "tool", "skill", "autonom", "task")):
            score += 1
        return max(1, min(score, 5))

    def _priority_label(self, score: int) -> str:
        if score >= 4:
            return "HIGH"
        if score <= 2:
            return "LOW"
        return "MED"

    def _priority_rank(self, priority: str | None) -> int:
        mapping = {"HIGH": 3, "MED": 2, "LOW": 1}
        return mapping.get((priority or "MED").upper(), 2)

    def _objective_key(self, label: str) -> str:
        return re.sub(r"[^a-z0-9]+", " ", label.lower()).strip()

    def _compact_text(self, text: str, limit: int = 96) -> str:
        compact = " ".join(text.split())
        if len(compact) <= limit:
            return compact
        return compact[: limit - 3].rstrip() + "..."

    def _mission_topic(self, text: str) -> str:
        lower = text.lower().replace("-", " ")
        if "chat" in lower and "context" in lower:
            return "Chat Context Flow"
        if "world model" in lower:
            return "World Model Update"
        if "tool" in lower or "skill" in lower:
            return "Tool and Skill Gap"
        if "review" in lower:
            return "Review and Decision"
        return self._compact_text(self._normalize_objective_label(text), 34)

    def _normalize_objective_label(self, text: str, limit: int = 72) -> str:
        cleaned = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
        cleaned = re.sub(r"`([^`]*)`", r"\1", cleaned)
        cleaned = cleaned.replace("—", " ").replace("–", " ")
        cleaned = re.sub(r"[*_#>|[\]{}]", " ", cleaned)
        cleaned = re.sub(r"\b(rapid typing|rapid keystrokes|screen flickering with data streams|go go go|okay okay okay)\b", " ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"^(ed|jet|spike|ein|faye|commander|system)\s*[:,-]\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"^(next task|next action|next team task|task|action)\s*:\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" .:-")
        if not cleaned:
            return "Clarify the next step"

        lower = cleaned.lower()
        if lower.startswith("respond to commander request"):
            cleaned = "Answer the commander request"
        elif lower.startswith("create code artifact for commander request"):
            cleaned = "Build the requested code artifact"
        elif lower.startswith("create tool or skill artifact for limitation"):
            cleaned = "Build a tool or skill artifact"
        elif lower.startswith("resolve limitation"):
            cleaned = f"Fix: {cleaned.split(':', 1)[1].strip()}" if ":" in cleaned else "Fix the reported limitation"
        elif lower.startswith("review limitation raised in"):
            cleaned = "Review the reported limitation"
        elif lower.startswith("implement system evolution"):
            cleaned = "Implement the proposed system change"
        elif lower.startswith("investigate and implement proposal"):
            cleaned = "Investigate the proposed system change"
        elif lower.startswith("resolve signal"):
            cleaned = "Resolve the current signal"
        elif "chat context" in lower:
            cleaned = "Improve chat context routing"
        elif "world model" in lower and any(token in lower for token in ("edit", "update", "expand", "fill")):
            cleaned = "Update world model state"
        elif "tool" in lower and "skill" in lower:
            cleaned = "Build a tool or skill prototype"
        elif "tool" in lower:
            cleaned = "Build a new tool prototype"
        elif "skill" in lower:
            cleaned = "Build a new skill prototype"
        elif "peer review" in lower or "peer-review" in lower:
            cleaned = "Review the latest mission result"
        elif "correlat" in lower and "relationship" in lower:
            cleaned = "Correlate detector output with guild relationships"
        elif "shared memory" in lower and any(token in lower for token in ("find", "locate", "surface")):
            cleaned = "Find the missing output in shared memory"
        else:
            cleaned = re.split(r"[.;!?]", cleaned, maxsplit=1)[0].strip()

        words = cleaned.split()
        if len(words) > 10:
            cleaned = " ".join(words[:10])
        cleaned = cleaned[:1].upper() + cleaned[1:]
        return self._compact_text(cleaned, limit)

    def _normalize_limitation_label(self, text: str) -> str:
        lower = text.lower().replace("-", " ")
        if "chat" in lower and "context" in lower:
            return "Chat context routing is too weak"
        if "world model" in lower:
            return "World model updates are incomplete"
        if "shared memory" in lower:
            return "Shared memory visibility is incomplete"
        return self._compact_text(self._normalize_objective_label(text), 64)

    def _infer_expected_output(self, text: str) -> str:
        lower = text.lower()
        if "review" in lower:
            return "Verdict, gap, and next task"
        if "answer" in lower or "respond" in lower:
            return "Direct answer, decision, and next task"
        if "world model" in lower:
            return "Updated entities, relationships, and risks"
        if "tool" in lower or "skill" in lower or "artifact" in lower or "code" in lower:
            return "Code artifact with file path and summary"
        if "verify" in lower:
            return "Verified claim with source and confidence"
        if "signal" in lower or "correlate" in lower or "map" in lower:
            return "Short decision note with overlaps and next task"
        return "Decision and next task"

    def _slugify(self, text: str) -> str:
        slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
        return slug or "artifact"

    def _language_extension(self, language: str) -> str:
        mapping = {
            "python": "py",
            "py": "py",
            "javascript": "js",
            "js": "js",
            "typescript": "ts",
            "ts": "ts",
            "json": "json",
            "yaml": "yaml",
            "yml": "yaml",
            "bash": "sh",
            "sh": "sh",
            "html": "html",
            "css": "css",
            "md": "md",
            "markdown": "md",
        }
        return mapping.get(language, "txt")

    def _extract_tags(self, text: str) -> list[str]:
        return [
            token.lower()
            for token in text.replace("'", " ").replace("-", " ").split()
            if len(token) >= 4
        ][:8]

    def _should_build_capability_now(self, text: str, sender_id: str | None) -> bool:
        lower = text.lower().replace("-", " ")
        explicit_build = any(token in lower for token in ("build", "implement", "create", "code", "tool", "skill"))
        if sender_id == "commander":
            return explicit_build
        return explicit_build and self._message_priority(text) >= 5

    def _should_route_chat_turn(self, message: Message, text: str) -> bool:
        if message.sender_id == "commander":
            return True
        if message.sender_id not in getattr(self.state, "agents", {}):
            return False
        channel = self.state.channel_manager.get(message.channel.value) if hasattr(self.state, "channel_manager") else None
        metadata = channel.metadata if channel else {}
        last_speaker = metadata.get("last_speaker_id")
        last_turn_at = float(metadata.get("last_turn_at", 0.0) or 0.0)
        if last_speaker == message.sender_id and (time.monotonic() - last_turn_at) < self._chat_turn_cooldown:
            return False
        lower = text.lower()
        if self._message_priority(text) >= 4:
            return True
        return any(
            token in lower
            for token in (
                "?",
                "decision",
                "review",
                "blocked",
                "need",
                "should",
                "next task",
                "world model",
                "tool",
                "skill",
                "mission",
            )
        )

    async def _coordinate_chat_turn(self, message: Message, mission: MissionConfig, objective: Objective | None) -> bool:
        agents = [agent for agent in self._available_agents() if agent.id != message.sender_id]
        if not agents:
            return False
        assignee, observers = self._select_chat_responder(agents, message, mission)
        if objective is not None:
            objective.assigned_to = assignee.id
            if objective.status == ObjectiveStatus.PENDING:
                objective.status = ObjectiveStatus.ACTIVE
                objective.progress = objective.progress or 10
        await self._publish_chat_assignment(message, mission, objective, assignee, observers)
        result = await assignee.run_task(
            self._build_chat_prompt(message, mission, assignee),
            message.channel,
            allow_tools=False,
        )
        if objective is not None:
            self._mark_objective_complete(mission, objective, assignee.id, result)
        self._remember_chat_turn(message.channel.value, source_message=message, speaker_id=assignee.id, observers=observers)
        await self._ingest_message_into_world_model(result)
        self._register_followup_objectives(mission, result, source="chat-turn")
        return True

    def _select_chat_responder(self, agents, message: Message, mission: MissionConfig):
        channel = self.state.channel_manager.get(message.channel.value) if hasattr(self.state, "channel_manager") else None
        metadata = channel.metadata if channel else {}
        last_speaker = metadata.get("last_speaker_id")
        active_assignments = {
            objective.assigned_to
            for objective in mission.objectives
            if objective.status in {ObjectiveStatus.PENDING, ObjectiveStatus.ACTIVE} and objective.assigned_to
        }
        tags = self._extract_tags(" ".join([
            message.channel.value,
            self._message_text(message),
            mission.name,
            " ".join(objective.label for objective in mission.objectives[:4]),
        ]))

        def score(agent) -> int:
            value = self._agent_score(agent, tags)
            if agent.id == last_speaker:
                value -= 3
            if agent.id in active_assignments:
                value += 2
            capability_bonus = sum(
                1
                for item in getattr(self.state, "autonomy_capabilities", [])
                if item.get("status") == "active" and agent.id in item.get("assigned_agents", [])
            )
            value += min(capability_bonus, 2)
            if agent.name.lower() in self._message_text(message).lower():
                value += 3
            return value

        ranked = sorted(agents, key=score, reverse=True)
        assignee = ranked[0] if ranked else agents[0]
        observers = [agent.name for agent in ranked[1:4]]
        return assignee, observers

    def _remember_chat_turn(self, channel_id: str, source_message: Message, speaker_id: str, observers: list[str]) -> None:
        channel = self.state.channel_manager.get(channel_id) if hasattr(self.state, "channel_manager") else None
        if not channel:
            return
        channel.metadata["last_turn_at"] = time.monotonic()
        channel.metadata["last_speaker_id"] = speaker_id
        channel.metadata["last_turn_source_id"] = source_message.id
        channel.metadata["last_turn_observers"] = observers

    def _agent_score(self, agent, tags: list[str]) -> int:
        haystack = " ".join([
            agent.name.lower(),
            agent.config.role.lower(),
            " ".join(skill.lower() for skill in agent.config.skills),
            " ".join(tool.lower() for tool in agent.config.tools),
        ])
        score = sum(2 for tag in tags if tag in haystack)

        tools = set(agent.config.tools)
        if any(tag in {"map", "signal", "question", "model", "facts"} for tag in tags):
            score += 2 * len(tools.intersection({"analyze", "memory", "research"}))
        if any(tag in {"verify", "evidence", "claim", "fresh"} for tag in tags):
            score += 2 * len(tools.intersection({"research", "web_search", "browser"}))
        if any(tag in {"review", "peer", "challenge"} for tag in tags):
            score += 2 * len(tools.intersection({"analyze", "memory"}))
        return score
