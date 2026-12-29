from __future__ import annotations

import html
import json
from typing import Any

from proposals.models import Proposal, ProposalEvent

OPENAPI_VERSION = "3.1.0"
SWAGGER_UI_VERSION = "5.18.2"


def _json_response(description: str, schema_ref: str) -> dict[str, Any]:
    return {
        "description": description,
        "content": {
            "application/json": {
                "schema": {"$ref": schema_ref},
            }
        },
    }


def _filter_query_parameters() -> list[dict[str, Any]]:
    return [
        {
            "name": "status",
            "in": "query",
            "required": False,
            "description": "Filter by one or more comma-separated proposal statuses (case-insensitive).",
            "schema": {
                "type": "string",
                "example": "SENT,SIGNED",
            },
        },
        {
            "name": "currency",
            "in": "query",
            "required": False,
            "description": "Filter by one or more comma-separated currencies (EUR, USD, XAF).",
            "schema": {
                "type": "string",
                "example": "EUR",
            },
        },
        {
            "name": "q",
            "in": "query",
            "required": False,
            "description": "Case-insensitive search across reference, title, client_name, client_company, and client_email (max 200 chars).",
            "schema": {
                "type": "string",
                "maxLength": 200,
            },
        },
    ]


def _proposal_id_parameter() -> dict[str, Any]:
    return {
        "name": "id",
        "in": "path",
        "required": True,
        "description": "Proposal UUID identifier.",
        "schema": {"type": "string", "format": "uuid"},
    }


def _public_token_parameter() -> dict[str, Any]:
    return {
        "name": "token",
        "in": "path",
        "required": True,
        "description": "TimestampSigner-signed public client portal token.",
        "schema": {"type": "string"},
    }


def _standard_error_responses(*codes: str) -> dict[str, Any]:
    mapping = {
        "400": {"$ref": "#/components/responses/BadRequest"},
        "401": {"$ref": "#/components/responses/Unauthorized"},
        "404": {"$ref": "#/components/responses/NotFound"},
        "409": {"$ref": "#/components/responses/Conflict"},
        "429": {"$ref": "#/components/responses/RateLimited"},
    }
    return {code: mapping[code] for code in codes if code in mapping}


def build_openapi_schema(*, server_url: str | None = None) -> dict[str, Any]:
    """Build a complete OpenAPI 3.1.0 specification for the CloseAI Proposals REST API."""
    status_enum = list(Proposal.Status.values)
    currency_enum = list(Proposal.Currency.values)
    event_type_enum = list(ProposalEvent.EventType.values)

    base_proposal_properties: dict[str, Any] = {
        "id": {"type": "string", "format": "uuid"},
        "reference": {"type": "string", "example": "CL-2026-001"},
        "title": {"type": "string"},
        "client_name": {"type": "string"},
        "client_company": {"type": "string"},
        "client_email": {"type": "string", "format": "email"},
        "currency": {"type": "string", "enum": currency_enum},
        "status": {"type": "string", "enum": status_enum},
        "executive_summary": {"type": "string"},
        "deliverables": {"type": "array", "items": {"type": "string"}},
        "tax_rate": {"type": "number", "minimum": 0, "maximum": 100},
        "deposit_percent": {"type": "integer", "minimum": 0, "maximum": 100},
        "validity_days": {"type": "integer", "minimum": 1, "maximum": 365},
        "sent_at": {"type": ["string", "null"], "format": "date-time"},
        "signed_at": {"type": ["string", "null"], "format": "date-time"},
        "signed_by_name": {"type": "string"},
        "signature_image": {"type": "string"},
        "signature_hash": {"type": "string"},
        "deposit_paid_at": {"type": ["string", "null"], "format": "date-time"},
        "view_count": {"type": "integer", "minimum": 0},
        "last_viewed_at": {"type": ["string", "null"], "format": "date-time"},
        "version": {"type": "integer", "minimum": 1},
        "created_at": {"type": ["string", "null"], "format": "date-time"},
        "updated_at": {"type": ["string", "null"], "format": "date-time"},
        "expires_at": {"type": ["string", "null"], "format": "date-time"},
        "line_items": {
            "type": "array",
            "items": {"$ref": "#/components/schemas/LineItem"},
        },
        "milestones": {
            "type": "array",
            "items": {"$ref": "#/components/schemas/Milestone"},
        },
        "subtotal": {"type": "number"},
        "tax": {"type": "number"},
        "total": {"type": "number"},
        "deposit_amount": {"type": "number"},
    }

    full_proposal_properties: dict[str, Any] = {
        **base_proposal_properties,
        "source_notes": {"type": "string"},
        "signed_ip": {"type": ["string", "null"]},
        "public_token": {"type": "string"},
        "events_count": {"type": "integer", "minimum": 0},
    }

    return {
        "openapi": OPENAPI_VERSION,
        "jsonSchemaDialect": "https://spec.openapis.org/oas/3.1/dialect/base",
        "info": {
            "title": "CloseAI Proposals REST API",
            "version": "1.1.0",
            "summary": "B2B Call-to-Proposal, Client E-Signature & 30% Deposit Pipeline API",
            "description": (
                "Layered Django 5.2 REST API powering discovery-call proposal generation, "
                "live milestone/line-item editing with optimistic locking, immutable audit logs, "
                "signed public client portals, accounting CSV exports, ORM pipeline analytics, "
                "and 3-tone FR/EN follow-ups."
            ),
            "contact": {"name": "CloseAI Engineering"},
            "license": {"name": "Proprietary"},
        },
        "servers": [
            {
                "url": (server_url or "/").rstrip("/") or "/",
                "description": "CloseAI Django REST API",
            }
        ],
        "tags": [
            {"name": "System", "description": "Health check, OpenAPI 3.1.0 schema, and Swagger UI"},
            {"name": "Proposals", "description": "Studio proposal lifecycle, live editing, analytics, and CSV export"},
            {"name": "Public Portal", "description": "TimestampSigner-authenticated client portal endpoints"},
        ],
        "paths": {
            "/api/health/": {
                "get": {
                    "tags": ["System"],
                    "operationId": "getHealth",
                    "summary": "Service health check",
                    "responses": {
                        "200": _json_response("Service is healthy", "#/components/schemas/HealthResponse"),
                        "503": _json_response(
                            "Service is degraded (database unavailable)",
                            "#/components/schemas/HealthResponse",
                        ),
                    },
                }
            },
            "/api/schema/": {
                "get": {
                    "tags": ["System"],
                    "operationId": "getOpenApiSchema",
                    "summary": "OpenAPI 3.1.0 JSON schema",
                    "responses": {
                        "200": {
                            "description": "OpenAPI 3.1.0 JSON document",
                            "content": {"application/json": {"schema": {"type": "object"}}},
                        },
                        **_standard_error_responses("429"),
                    },
                }
            },
            "/api/docs/": {
                "get": {
                    "tags": ["System"],
                    "operationId": "getSwaggerUiDocs",
                    "summary": "Interactive Swagger UI HTML documentation",
                    "responses": {
                        "200": {
                            "description": "Swagger UI HTML page",
                            "content": {"text/html": {"schema": {"type": "string"}}},
                        }
                    },
                }
            },
            "/api/proposals/": {
                "get": {
                    "tags": ["Proposals"],
                    "operationId": "listProposals",
                    "summary": "List proposals with optional status, currency, and search (?status=&currency=&q=) filters",
                    "parameters": _filter_query_parameters(),
                    "responses": {
                        "200": _json_response("Filtered proposal list", "#/components/schemas/ProposalListResponse"),
                        **_standard_error_responses("400", "429"),
                    },
                }
            },
            "/api/proposals/analytics/": {
                "get": {
                    "tags": ["Proposals"],
                    "operationId": "getProposalAnalytics",
                    "summary": "Retrieve ORM-aggregated pipeline KPIs, weighted revenue forecast, and engagement analytics",
                    "parameters": _filter_query_parameters(),
                    "responses": {
                        "200": _json_response("Pipeline KPIs and weighted revenue forecast", "#/components/schemas/ProposalAnalyticsResponse"),
                        **_standard_error_responses("400", "429"),
                    },
                }
            },
            "/api/proposals/export.csv": {
                "get": {
                    "tags": ["Proposals"],
                    "operationId": "exportProposalsCsv",
                    "summary": "Export filtered proposals as an accounting-ready UTF-8 BOM CSV with formula-injection protection",
                    "parameters": _filter_query_parameters(),
                    "responses": {
                        "200": {
                            "description": "UTF-8 BOM CSV attachment",
                            "headers": {
                                "Content-Disposition": {"schema": {"type": "string"}},
                                "X-Export-Count": {"schema": {"type": "string"}},
                            },
                            "content": {"text/csv": {"schema": {"type": "string"}}},
                        },
                        **_standard_error_responses("400", "429"),
                    },
                }
            },
            "/api/proposals/generate/": {
                "post": {
                    "tags": ["Proposals"],
                    "operationId": "generateProposal",
                    "summary": "Generate a priced proposal from discovery call notes",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/GenerateProposalRequest"}
                            }
                        },
                    },
                    "responses": {
                        "201": _json_response("Created proposal", "#/components/schemas/ProposalGenerateResponse"),
                        **_standard_error_responses("400", "429"),
                    },
                }
            },
            "/api/proposals/{id}/": {
                "parameters": [_proposal_id_parameter()],
                "get": {
                    "tags": ["Proposals"],
                    "operationId": "getProposal",
                    "summary": "Retrieve proposal details",
                    "responses": {
                        "200": _json_response("Proposal details", "#/components/schemas/Proposal"),
                        **_standard_error_responses("404", "429"),
                    },
                },
                "patch": {
                    "tags": ["Proposals"],
                    "operationId": "patchProposal",
                    "summary": "Live-edit proposal metadata, line items, and milestones (100% guard + optimistic locking)",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/PatchProposalRequest"}
                            }
                        },
                    },
                    "responses": {
                        "200": _json_response("Updated proposal", "#/components/schemas/Proposal"),
                        **_standard_error_responses("400", "404", "409", "429"),
                    },
                },
                "delete": {
                    "tags": ["Proposals"],
                    "operationId": "deleteProposal",
                    "summary": "Delete a proposal and its line items",
                    "responses": {
                        "200": _json_response("Deletion confirmation", "#/components/schemas/DeleteProposalResponse"),
                        **_standard_error_responses("404", "429"),
                    },
                },
            },
            "/api/proposals/{id}/duplicate/": {
                "parameters": [_proposal_id_parameter()],
                "post": {
                    "tags": ["Proposals"],
                    "operationId": "duplicateProposal",
                    "summary": "Duplicate a proposal into a fresh DRAFT",
                    "responses": {
                        "201": _json_response("Duplicated draft proposal", "#/components/schemas/Proposal"),
                        **_standard_error_responses("404", "429"),
                    },
                },
            },
            "/api/proposals/{id}/events/": {
                "parameters": [_proposal_id_parameter()],
                "get": {
                    "tags": ["Proposals"],
                    "operationId": "listProposalEvents",
                    "summary": "Retrieve the immutable audit event timeline for a proposal",
                    "parameters": [
                        {
                            "name": "event_type",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "string", "enum": event_type_enum},
                        },
                        {
                            "name": "order",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "string", "enum": ["asc", "desc"], "default": "desc"},
                        },
                        {
                            "name": "limit",
                            "in": "query",
                            "required": False,
                            "schema": {"type": "integer", "minimum": 1, "maximum": 200},
                        },
                    ],
                    "responses": {
                        "200": _json_response("Proposal audit events", "#/components/schemas/ProposalEventsResponse"),
                        **_standard_error_responses("400", "404", "429"),
                    },
                },
            },
            "/api/proposals/{id}/follow-up/": {
                "parameters": [_proposal_id_parameter()],
                "post": {
                    "tags": ["Proposals"],
                    "operationId": "generateProposalFollowUp",
                    "summary": "Generate a 3-tone (consultative, executive, urgent) FR/EN follow-up message",
                    "requestBody": {
                        "required": False,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/FollowUpRequest"}
                            }
                        },
                    },
                    "responses": {
                        "200": _json_response("Generated follow-up message", "#/components/schemas/FollowUpResponse"),
                        **_standard_error_responses("400", "404", "429"),
                    },
                },
            },
            "/api/proposals/{id}/send/": {
                "parameters": [_proposal_id_parameter()],
                "post": {
                    "tags": ["Proposals"],
                    "operationId": "sendProposal",
                    "summary": "Mark proposal as SENT",
                    "responses": {
                        "200": _json_response("Sent proposal", "#/components/schemas/Proposal"),
                        **_standard_error_responses("404", "409", "429"),
                    },
                },
            },
            "/api/proposals/{id}/sign/": {
                "parameters": [_proposal_id_parameter()],
                "post": {
                    "tags": ["Proposals"],
                    "operationId": "signProposal",
                    "summary": "Record binding client e-signature (SIGNED)",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/SignProposalRequest"}
                            }
                        },
                    },
                    "responses": {
                        "200": _json_response("Signed proposal", "#/components/schemas/Proposal"),
                        **_standard_error_responses("400", "404", "409", "429"),
                    },
                },
            },
            "/api/proposals/{id}/pay-deposit/": {
                "parameters": [_proposal_id_parameter()],
                "post": {
                    "tags": ["Proposals"],
                    "operationId": "payProposalDeposit",
                    "summary": "Confirm 30% deposit payment (DEPOSIT_PAID)",
                    "responses": {
                        "200": _json_response("Deposit-paid proposal", "#/components/schemas/Proposal"),
                        **_standard_error_responses("404", "409", "429"),
                    },
                },
            },
            "/api/public/proposals/{token}/": {
                "parameters": [_public_token_parameter()],
                "get": {
                    "tags": ["Public Portal"],
                    "operationId": "getPublicProposal",
                    "summary": "Retrieve signed-token client portal view with atomic view_count tracking",
                    "responses": {
                        "200": _json_response("Client-safe proposal projection", "#/components/schemas/PublicProposal"),
                        **_standard_error_responses("401", "404", "429"),
                    },
                },
            },
            "/api/public/proposals/{token}/sign/": {
                "parameters": [_public_token_parameter()],
                "post": {
                    "tags": ["Public Portal"],
                    "operationId": "signPublicProposal",
                    "summary": "Record binding client e-signature via signed public portal token",
                    "requestBody": {
                        "required": True,
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/SignProposalRequest"}
                            }
                        },
                    },
                    "responses": {
                        "200": _json_response("Signed public proposal projection", "#/components/schemas/PublicProposal"),
                        **_standard_error_responses("400", "401", "404", "409", "429"),
                    },
                },
            },
            "/api/public/proposals/{token}/pay-deposit/": {
                "parameters": [_public_token_parameter()],
                "post": {
                    "tags": ["Public Portal"],
                    "operationId": "payPublicProposalDeposit",
                    "summary": "Confirm client deposit payment via signed public portal token",
                    "responses": {
                        "200": _json_response("Deposit-paid public proposal projection", "#/components/schemas/PublicProposal"),
                        **_standard_error_responses("401", "404", "409", "429"),
                    },
                },
            },
        },
        "components": {
            "schemas": {
                "ErrorEnvelope": {
                    "type": "object",
                    "required": ["error", "code", "status", "details"],
                    "properties": {
                        "error": {"type": "string"},
                        "code": {"type": "string"},
                        "status": {"type": "integer"},
                        "details": {"type": "object", "additionalProperties": True},
                    },
                },
                "HealthResponse": {
                    "type": "object",
                    "required": ["status", "service", "database", "timestamp"],
                    "properties": {
                        "status": {"type": "string", "enum": ["ok", "degraded"], "example": "ok"},
                        "service": {"type": "string", "example": "closeai-backend"},
                        "database": {"type": "string", "enum": ["ok", "unavailable"], "example": "ok"},
                        "timestamp": {"type": "string", "format": "date-time"},
                    },
                },
                "DeleteProposalResponse": {
                    "type": "object",
                    "required": ["deleted", "id"],
                    "properties": {
                        "deleted": {"type": "boolean"},
                        "id": {"type": "string", "format": "uuid"},
                    },
                },
                "LineItem": {
                    "type": "object",
                    "required": ["id", "title", "description", "quantity", "unit_price", "line_total"],
                    "properties": {
                        "id": {"type": "integer"},
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "quantity": {"type": "number", "minimum": 0},
                        "unit_price": {"type": "number", "minimum": 0},
                        "line_total": {"type": "number", "minimum": 0},
                    },
                },
                "LineItemInput": {
                    "type": "object",
                    "required": ["title"],
                    "properties": {
                        "title": {"type": "string"},
                        "description": {"type": "string"},
                        "quantity": {"type": "number", "minimum": 0},
                        "unit_price": {"type": "number", "minimum": 0},
                        "days": {"type": "number", "minimum": 0},
                        "daily_rate": {"type": "number", "minimum": 0},
                    },
                },
                "Milestone": {
                    "type": "object",
                    "required": ["id", "title", "due_offset", "percentage", "amount"],
                    "properties": {
                        "id": {"type": "integer"},
                        "title": {"type": "string"},
                        "due_offset": {"type": "string"},
                        "percentage": {"type": "integer", "minimum": 0, "maximum": 100},
                        "amount": {"type": ["number", "null"]},
                    },
                },
                "MilestoneInput": {
                    "type": "object",
                    "required": ["title", "percentage"],
                    "properties": {
                        "title": {"type": "string"},
                        "due_offset": {"type": "string"},
                        "percentage": {"type": "integer", "minimum": 0, "maximum": 100},
                    },
                },
                "PublicProposal": {
                    "type": "object",
                    "required": ["id", "reference", "title", "client_name", "currency", "status", "total"],
                    "properties": base_proposal_properties,
                },
                "Proposal": {
                    "type": "object",
                    "required": [
                        "id",
                        "reference",
                        "title",
                        "client_name",
                        "currency",
                        "status",
                        "total",
                        "public_token",
                        "events_count",
                    ],
                    "properties": full_proposal_properties,
                },
                "ProposalGenerateResponse": {
                    "type": "object",
                    "required": ["id", "reference", "status", "engine"],
                    "properties": {
                        **full_proposal_properties,
                        "engine": {"type": "string", "enum": ["deterministic", "groq"]},
                    },
                },
                "ProposalListResponse": {
                    "type": "object",
                    "required": ["proposals", "count", "filters"],
                    "properties": {
                        "proposals": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/Proposal"},
                        },
                        "count": {"type": "integer", "minimum": 0},
                        "filters": {
                            "type": "object",
                            "properties": {
                                "status": {"type": ["string", "null"]},
                                "currency": {"type": ["string", "null"]},
                                "q": {"type": ["string", "null"]},
                            },
                        },
                    },
                },
                "ProposalAnalyticsResponse": {
                    "type": "object",
                    "required": ["filters", "summary", "engagement", "weights", "by_status", "by_currency"],
                    "properties": {
                        "filters": {"type": "object", "additionalProperties": True},
                        "summary": {"type": "object", "additionalProperties": True},
                        "engagement": {"type": "object", "additionalProperties": True},
                        "weights": {"type": "object", "additionalProperties": {"type": "number"}},
                        "by_status": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
                        "by_currency": {"type": "object", "additionalProperties": True},
                    },
                },
                "ProposalEvent": {
                    "type": "object",
                    "required": ["id", "proposal_id", "event_type", "actor", "payload", "created_at"],
                    "properties": {
                        "id": {"type": "string", "format": "uuid"},
                        "proposal_id": {"type": "string", "format": "uuid"},
                        "event_type": {"type": "string", "enum": event_type_enum},
                        "actor": {"type": "string"},
                        "ip_address": {"type": ["string", "null"]},
                        "payload": {"type": "object", "additionalProperties": True},
                        "created_at": {"type": ["string", "null"], "format": "date-time"},
                    },
                },
                "ProposalEventsResponse": {
                    "type": "object",
                    "required": ["proposal_id", "reference", "count", "total_count", "events"],
                    "properties": {
                        "proposal_id": {"type": "string", "format": "uuid"},
                        "reference": {"type": "string"},
                        "count": {"type": "integer", "minimum": 0},
                        "total_count": {"type": "integer", "minimum": 0},
                        "events": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/ProposalEvent"},
                        },
                    },
                },
                "GenerateProposalRequest": {
                    "type": "object",
                    "required": ["notes"],
                    "properties": {
                        "notes": {"type": "string"},
                        "client_name": {"type": "string"},
                        "client_company": {"type": "string"},
                        "client_email": {"type": "string", "format": "email"},
                        "currency": {"type": "string", "enum": currency_enum, "default": "EUR"},
                        "lang": {"type": "string", "enum": ["en", "fr"], "default": "en"},
                        "tax_rate": {"type": "number", "minimum": 0, "maximum": 100},
                        "deposit_percent": {"type": "integer", "minimum": 0, "maximum": 100},
                        "validity_days": {"type": "integer", "minimum": 1, "maximum": 365},
                    },
                },
                "PatchProposalRequest": {
                    "type": "object",
                    "properties": {
                        "expected_version": {"type": "integer", "minimum": 1},
                        "title": {"type": "string"},
                        "client_name": {"type": "string"},
                        "client_company": {"type": "string"},
                        "client_email": {"type": "string", "format": "email"},
                        "currency": {"type": "string", "enum": currency_enum},
                        "executive_summary": {"type": "string"},
                        "notes": {"type": "string"},
                        "deliverables": {"type": "array", "items": {"type": "string"}},
                        "tax_rate": {"type": "number", "minimum": 0, "maximum": 100},
                        "deposit_percent": {"type": "integer", "minimum": 0, "maximum": 100},
                        "validity_days": {"type": "integer", "minimum": 1, "maximum": 365},
                        "line_items": {"type": "array", "items": {"$ref": "#/components/schemas/LineItemInput"}},
                        "milestones": {"type": "array", "items": {"$ref": "#/components/schemas/MilestoneInput"}},
                    },
                },
                "SignProposalRequest": {
                    "type": "object",
                    "required": ["signerName"],
                    "properties": {
                        "signerName": {"type": "string"},
                        "signatureImage": {"type": "string", "description": "Optional base64 image data URI"},
                    },
                },
                "FollowUpRequest": {
                    "type": "object",
                    "properties": {
                        "tone": {"type": "string", "enum": ["consultative", "executive", "urgent"], "default": "consultative"},
                        "lang": {"type": "string", "enum": ["en", "fr"], "default": "en"},
                        "customContext": {"type": "string", "maxLength": 2000},
                        "publicUrl": {"type": "string", "maxLength": 512},
                    },
                },
                "FollowUpResponse": {
                    "type": "object",
                    "required": ["proposal_id", "reference", "status", "tone", "lang", "subject", "body", "call_to_action", "engine"],
                    "properties": {
                        "proposal_id": {"type": "string", "format": "uuid"},
                        "reference": {"type": "string"},
                        "status": {"type": "string", "enum": status_enum},
                        "events_count": {"type": "integer", "minimum": 0},
                        "tone": {"type": "string", "enum": ["consultative", "executive", "urgent"]},
                        "lang": {"type": "string", "enum": ["en", "fr"]},
                        "subject": {"type": "string"},
                        "body": {"type": "string"},
                        "call_to_action": {"type": "string"},
                        "engine": {"type": "string", "enum": ["deterministic", "groq"]},
                    },
                },
            },
            "responses": {
                "BadRequest": {
                    "description": "Invalid payload or query filter",
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}},
                },
                "Unauthorized": {
                    "description": "Invalid or expired public portal token",
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}},
                },
                "NotFound": {
                    "description": "Proposal resource not found",
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}},
                },
                "Conflict": {
                    "description": "FSM transition conflict, locked signed proposal, or version conflict",
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}},
                },
                "RateLimited": {
                    "description": "Sliding-window rate limit exceeded",
                    "headers": {
                        "Retry-After": {"schema": {"type": "string"}},
                        "X-RateLimit-Limit": {"schema": {"type": "string"}},
                        "X-RateLimit-Remaining": {"schema": {"type": "string"}},
                        "X-RateLimit-Reset": {"schema": {"type": "string"}},
                    },
                    "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorEnvelope"}}},
                },
            },
        },
    }


def build_swagger_ui_html(*, schema_url: str = "/api/schema/") -> str:
    """Render a zero-dependency Swagger UI HTML page backed by OpenAPI 3.1.0."""
    safe_href = html.escape(schema_url, quote=True)
    js_url = json.dumps(schema_url)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>CloseAI Proposals API — Swagger UI (OpenAPI 3.1.0)</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@{SWAGGER_UI_VERSION}/swagger-ui.css" />
  <style>
    :root {{ color-scheme: light; }}
    body {{ margin: 0; background: #f8fafc; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }}
    .closeai-docs-bar {{
      display: flex; align-items: center; justify-content: space-between;
      padding: 12px 24px; background: #0f172a; color: #f8fafc;
      border-bottom: 1px solid #1e293b; font-size: 14px;
    }}
    .closeai-docs-bar strong {{ letter-spacing: -0.01em; }}
    .closeai-docs-links {{ display: flex; gap: 16px; }}
    .closeai-docs-links a {{ color: #93c5fd; text-decoration: none; font-weight: 500; }}
    .closeai-docs-links a:hover {{ text-decoration: underline; }}
    #swagger-ui {{ max-width: 1200px; margin: 0 auto; padding-bottom: 48px; }}
  </style>
</head>
<body>
  <header class="closeai-docs-bar">
    <strong>CloseAI Proposals REST API · OpenAPI {OPENAPI_VERSION}</strong>
    <nav class="closeai-docs-links" aria-label="API Documentation Links">
      <a href="{safe_href}">OpenAPI JSON</a>
      <a href="/api/health/">Health</a>
    </nav>
  </header>
  <main id="swagger-ui"></main>
  <noscript>
    <p style="padding: 24px;">JavaScript is required for interactive Swagger UI. Inspect the raw specification at <a href="{safe_href}">{safe_href}</a>.</p>
  </noscript>
  <script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@{SWAGGER_UI_VERSION}/swagger-ui-bundle.js"></script>
  <script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@{SWAGGER_UI_VERSION}/swagger-ui-standalone-preset.js"></script>
  <script>
    window.addEventListener("DOMContentLoaded", function () {{
      if (typeof window.SwaggerUIBundle === "function") {{
        window.SwaggerUIBundle({{
          url: {js_url},
          dom_id: "#swagger-ui",
          deepLinking: true,
          displayRequestDuration: true,
          persistAuthorization: true,
          presets: [
            window.SwaggerUIBundle.presets.apis,
            window.SwaggerUIStandalonePreset,
          ],
          layout: "BaseLayout",
        }});
      }}
    }});
  </script>
</body>
</html>
"""
