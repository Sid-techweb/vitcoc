import io

import pytest
from fastapi import HTTPException
from PIL import Image

import backend.projects.router as project_api


def _sample_image() -> bytes:
    with io.BytesIO() as buf:
        Image.new("RGB", (16, 8)).save(buf, "PNG")
        return buf.getvalue()


def test_incompatible_aspect_ratio_is_rejected_before_resize(monkeypatch):
    monkeypatch.setattr(project_api, "MIN_SIDE", 12)
    monkeypatch.setattr(project_api, "MAX_SIDE", 18)
    with pytest.raises(HTTPException) as error:
        project_api._inspect(_sample_image(), "sample.png")
    assert error.value.status_code == 422


def test_pixel_budget_also_applies_to_normalized_dimensions(monkeypatch):
    monkeypatch.setattr(project_api, "MAX_PIXELS", 240)
    monkeypatch.setattr(project_api, "MIN_SIDE", 12)
    with pytest.raises(HTTPException) as error:
        project_api._inspect(_sample_image(), "sample.png")
    assert error.value.status_code == 413


def test_resized_png_cannot_exceed_upload_byte_budget(monkeypatch):
    image = _sample_image()
    monkeypatch.setattr(project_api, "MAX_BYTES", len(image))
    with pytest.raises(HTTPException) as error:
        project_api._inspect(image, "sample.png")
    assert error.value.status_code == 413
