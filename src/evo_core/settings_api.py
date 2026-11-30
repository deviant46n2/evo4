"""HTTP API for the shared application settings registry."""
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, Strict, field_validator

from . import settings


class SettingUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: Any
    expected_revision: int = Field(ge=0, strict=True)
    change_summary: str = Field(default="Changed in Settings", max_length=1000)


class SettingRestoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0, strict=True)


def build_settings_router(store, assistant):
    router = APIRouter(prefix="/api/v1", tags=["settings"])

    @router.get("/settings")
    def get_settings():
        try:
            return settings.list_settings(store, assistant)
        except Exception as exc:
            raise HTTPException(status_code=500, detail="Could not read application settings") from exc

    @router.patch("/settings/{setting_key:path}")
    def patch_setting(setting_key: str, payload: SettingUpdateRequest):
        try:
            return settings.update_setting(
                store, assistant, setting_key, payload.value,
                expected_revision=payload.expected_revision,
                source="settings_ui", change_summary=payload.change_summary,
            )
        except settings.SettingsConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except settings.SettingsValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail="Could not update application setting") from exc

    @router.get("/settings/history")
    def get_settings_history(limit: int = 50):
        try:
            return {"items": settings.list_setting_history(store, limit=limit)}
        except Exception as exc:
            raise HTTPException(status_code=500, detail="Could not read settings history") from exc

    @router.post("/settings/history/{change_id}/restore")
    def restore_setting(change_id: int, payload: SettingRestoreRequest):
        if change_id < 1:
            raise HTTPException(status_code=422, detail="change_id must be positive")
        try:
            return settings.restore_setting(
                store, assistant, change_id,
                expected_revision=payload.expected_revision,
            )
        except settings.SettingsConflictError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except settings.SettingsValidationError as exc:
            raise HTTPException(status_code=404 if "not found" in str(exc).lower() else 422, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=500, detail="Could not restore application setting") from exc

    return router
