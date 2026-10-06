"""Presentation boundary for the LAMBDA MVC front-end."""

from __future__ import annotations

from flask import render_template

from model import ApplicationModel


def render_index(model: ApplicationModel, notice: object | None = None):
    """Build the template context without performing language operations."""

    return render_template(
        "index.html",
        model=model,
        notice=notice,
        action_names=("lint", "interpret", "typecheck", "compile", "execute"),
    )
