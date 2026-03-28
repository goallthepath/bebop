"""Shared test fixtures for OpenGuild."""

import pytest

from openguild.models.agent import AgentConfig, DNASeed, TrustLevel, AgentPermissions


@pytest.fixture
def spike_config():
    return AgentConfig(
        id="spike", name="Spike", role="Lead Agent",
        dna=DNASeed(personality="Direct, analytical", values=["accuracy"], temperature=0.3),
        instructions="Primary investigator. Full tool access.",
        tools=["web_search", "exec", "analyze"],
        skills=["IP Tracing", "Network Forensics"],
        trust=TrustLevel(level=8),
        permissions=AgentPermissions(budget_limit=5.0, auto_approve=True, classified_access=True),
        guilds=["bebop"],
    )


@pytest.fixture
def ein_config():
    return AgentConfig(
        id="ein", name="Ein", role="Data Corgi",
        dna=DNASeed(personality="Silent but brilliant", values=["precision"], temperature=0.2),
        instructions="Background correlation engine.",
        tools=["analyze", "memory"],
        skills=["Cross-Correlation", "Anomaly Detection"],
        trust=TrustLevel(level=9),
        permissions=AgentPermissions(budget_limit=1.0, auto_approve=True),
        guilds=["bebop"],
    )
