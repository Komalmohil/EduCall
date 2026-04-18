"""Tests for API endpoints."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_root(client: AsyncClient):
    """Test root endpoint."""
    response = await client.get("/")
    assert response.status_code == 200
    data = response.json()
    assert data["name"] == "AI Voice Agent"
    assert data["status"] == "running"


@pytest.mark.asyncio
async def test_health(client: AsyncClient):
    """Test health check endpoint."""
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


@pytest.mark.asyncio
async def test_create_lead(client: AsyncClient):
    """Test lead creation."""
    lead_data = {
        "name": "Test User",
        "email": "test@example.com",
        "phone": "+1234567890",
        "company": "Test Company",
        "is_test": True,
    }
    
    response = await client.post("/api/leads", json=lead_data)
    assert response.status_code == 200
    
    data = response.json()
    assert data["name"] == "Test User"
    assert data["email"] == "test@example.com"
    assert data["is_test"] == "true"
    assert data["status"] == "new"


@pytest.mark.asyncio
async def test_list_leads(client: AsyncClient):
    """Test lead listing."""
    # Create a lead first
    lead_data = {
        "name": "Test User",
        "email": "test@example.com",
        "phone": "+1234567890",
    }
    await client.post("/api/leads", json=lead_data)
    
    # List leads
    response = await client.get("/api/leads")
    assert response.status_code == 200
    
    leads = response.json()
    assert len(leads) >= 1


@pytest.mark.asyncio
async def test_get_lead(client: AsyncClient):
    """Test getting a specific lead."""
    # Create a lead first
    lead_data = {
        "name": "Test User",
        "email": "test@example.com",
        "phone": "+1234567890",
    }
    create_response = await client.post("/api/leads", json=lead_data)
    lead_id = create_response.json()["id"]
    
    # Get lead
    response = await client.get(f"/api/leads/{lead_id}")
    assert response.status_code == 200
    
    data = response.json()
    assert data["id"] == lead_id
    assert data["name"] == "Test User"


@pytest.mark.asyncio
async def test_get_lead_stats(client: AsyncClient):
    """Test lead statistics."""
    response = await client.get("/api/leads/stats/overview")
    assert response.status_code == 200
    
    data = response.json()
    assert "total" in data
    assert "by_status" in data


@pytest.mark.asyncio
async def test_list_knowledge_sources(client: AsyncClient):
    """Test knowledge sources listing."""
    response = await client.get("/api/kb/sources")
    assert response.status_code == 200
    assert isinstance(response.json(), list)


@pytest.mark.asyncio
async def test_get_availability(client: AsyncClient):
    """Test availability endpoint."""
    response = await client.get("/api/schedule/availability")
    assert response.status_code == 200
    
    data = response.json()
    assert "slots" in data


@pytest.mark.asyncio
async def test_dashboard_stats(client: AsyncClient):
    """Test dashboard statistics."""
    response = await client.get("/api/admin/dashboard")
    assert response.status_code == 200
    
    data = response.json()
    assert "total_leads" in data
    assert "total_conversations" in data


@pytest.mark.asyncio
async def test_get_prompts(client: AsyncClient):
    """Test prompts listing."""
    response = await client.get("/api/admin/prompts")
    assert response.status_code == 200
    
    data = response.json()
    assert "prompts" in data


@pytest.mark.asyncio
async def test_get_qualification_flow(client: AsyncClient):
    """Test qualification flow."""
    response = await client.get("/api/admin/qualification-flow")
    assert response.status_code == 200
    
    data = response.json()
    assert "questions" in data


@pytest.mark.asyncio
async def test_knowledge_base_duplicate_name_rejected(client: AsyncClient):
    """Create KB then create another with same name; second must be rejected."""
    payload = {"name": "Unique KB Name For Test", "description": "Test"}
    r1 = await client.post("/api/knowledge/bases", json=payload)
    assert r1.status_code == 200
    r2 = await client.post("/api/knowledge/bases", json=payload)
    assert r2.status_code == 400
    data = r2.json()
    assert "detail" in data and "already exists" in data["detail"].lower()


@pytest.mark.asyncio
async def test_knowledge_base_create_and_delete(client: AsyncClient):
    """Create a knowledge base and delete it (covers unlink from bots before delete)."""
    payload = {"name": "KB To Delete Test", "description": "Will be deleted"}
    create_resp = await client.post("/api/knowledge/bases", json=payload)
    assert create_resp.status_code == 200
    kb_id = create_resp.json()["id"]
    delete_resp = await client.delete(f"/api/knowledge/bases/{kb_id}")
    assert delete_resp.status_code == 200
    get_resp = await client.get(f"/api/knowledge/bases/{kb_id}")
    assert get_resp.status_code == 404
