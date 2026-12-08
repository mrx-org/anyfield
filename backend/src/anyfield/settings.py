"""Settings of a logged-in user: language, colour theme (a built-in one or the user's
own, `custom`, edited in the theme editor), light/dark and whether MCP Apps take the
chat's colours. Stored per user (`u:<user id>`), used by the website
and every MCP App as their defaults. Without a login (the shared `visitor`) nothing
is stored: the tools say so."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from fastmcp.apps.config import AppConfig
from pydantic import BaseModel, ConfigDict, Field

from .args import OptionalSessionKey
from .auth import current_user
from .store import SessionStore

Locale = Literal["en", "de", "es", "fr", "it"]
Mode = Literal["light", "dark", "auto"]
# The colour themes of Skeleton (the UI library); the default is cerberus
THEMES = (
    "catppuccin", "cerberus", "concord", "crimson", "dracula", "fennec", "hamlindigo", "legacy",
    "mint", "modern", "mona", "nosh", "nouveau", "pine", "reign", "rocket", "rose", "rosepine",
    "sahara", "seafoam", "terminus", "vintage", "vox", "wintry",
)  # fmt: skip
Theme = Literal[THEMES]  # type: ignore[valid-type]
ThemeChoice = Literal[(*THEMES, "custom")]  # type: ignore[valid-type]
Shadow = Literal["none", "sm", "md", "lg", "xl", "2xl"]
Hex = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
Font = Annotated[str, Field(max_length=300, pattern=r"^[A-Za-z0-9_ ,'\".-]+$")]
THEME_EDITOR_APP_URI = "ui://anyfield/theme-editor.html"
NOT_SAVED = "Not saved: settings are kept only for a logged-in user (this call has no login)."


class CustomColors(BaseModel):
    """Base colour per palette (#rrggbb); its shades are made from it (its 500)."""

    model_config = ConfigDict(extra="forbid")

    primary: Hex | None = None
    secondary: Hex | None = None
    tertiary: Hex | None = None
    success: Hex | None = None
    warning: Hex | None = None
    error: Hex | None = None
    surface: Hex | None = Field(default=None, description="Backgrounds, borders and text")


class CustomTheme(BaseModel):
    """The user's own theme: a built-in one as base with some values changed (null: as
    the base). Same form as the frontend's (lib/customtheme.ts) and a theme.json."""

    model_config = ConfigDict(extra="forbid")

    base: Theme = Field(description="The built-in theme it starts from")
    colors: CustomColors | None = None
    font_base: Font | None = Field(default=None, description="CSS font list for text")
    font_heading: Font | None = Field(default=None, description="CSS font list for headings")
    text_scaling: float | None = Field(default=None, ge=0.75, le=1.5, description="Factor on font sizes")
    spacing: float | None = Field(
        default=None,
        ge=0.1,
        le=0.4,
        description="Spacing unit in rem (default 0.25): all paddings and gaps scale with it",
    )
    radius_base: float | None = Field(
        default=None, ge=0, le=2, description="Corners of buttons, inputs (rem)"
    )
    radius_container: float | None = Field(
        default=None, ge=0, le=2, description="Corners of cards, dialogs (rem)"
    )
    border_width: float | None = Field(default=None, ge=0, le=4, description="Border width (px)")
    shadow: Shadow | None = Field(default=None, description="Shadow of dialogs and popups; default xl")


class UserSettings(BaseModel):
    """null: not set (the default applies)."""

    model_config = ConfigDict(extra="forbid")

    locale: Locale | None = Field(
        default=None, description="Language of the UI; null: the chat's or browser's"
    )
    theme: ThemeChoice | None = Field(
        default=None, description="Colour theme, or custom (custom_theme); null: cerberus"
    )
    mode: Mode | None = Field(
        default=None, description="light, dark or auto (the chat's or system's); null: auto"
    )
    chat_theme: bool | None = Field(
        default=None,
        description="In a chat, take the chat's colours where it sends them (else the theme); null: true",
    )
    custom_theme: CustomTheme | None = Field(
        default=None, description="The user's own theme, used with theme custom"
    )


SETTINGS = ("locale", "theme", "mode", "chat_theme", "custom_theme")


def register(
    mcp: FastMCP,
    store: SessionStore,
    *,
    opened: Callable[[str | None], Awaitable[dict[str, Any]]],
    app_html: Callable[[str, str, str], None],
) -> None:
    @mcp.tool(annotations={"readOnlyHint": True})
    async def get_user_settings() -> dict[str, Any]:
        """The logged-in user's settings for anyfield's UI (website and MCP Apps):
        `locale`, `theme`, `mode`, `chat_theme`, `custom_theme`; null where not set. `saved` is false
        without a login (then all are null)."""
        user = current_user()
        settings = await store.get_settings(user.id) if user else None
        return {"saved": user is not None, **(settings or UserSettings()).model_dump()}

    @mcp.tool
    async def set_user_settings(
        locale: Annotated[Locale | None, Field(description="Language of the UI")] = None,
        theme: Annotated[
            ThemeChoice | None,
            Field(description=f"Colour theme: {', '.join(THEMES)}, or custom (custom_theme)"),
        ] = None,
        mode: Annotated[
            Mode | None, Field(description="light, dark, or auto (as the chat or system)")
        ] = None,
        chat_theme: Annotated[
            bool | None,
            Field(description="In a chat, take the chat's colours where it sends them (else the theme)"),
        ] = None,
        custom_theme: Annotated[
            CustomTheme | None,
            Field(description="The user's own theme (replaces the stored one); shown with theme custom"),
        ] = None,
        reset: Annotated[
            list[Literal[SETTINGS]] | None,  # type: ignore[valid-type]
            Field(description="Settings to set back to their default"),
        ] = None,
    ) -> dict[str, Any]:
        """Change the user's settings for anyfield's UI, e.g. the language to the one of
        the conversation, a colour theme, or light/dark. They apply to the website and
        every MCP App the user opens later (an open one on its next load). Arguments
        left out stay. Only with a login: without one nothing is saved (`saved: false`,
        `warning`)."""
        user = current_user()
        current = (await store.get_settings(user.id) if user else None) or UserSettings()
        changes = {
            k: v
            for k, v in {
                "locale": locale,
                "theme": theme,
                "mode": mode,
                "chat_theme": chat_theme,
                "custom_theme": custom_theme,
            }.items()
            if v is not None
        }
        new = current.model_copy(update={**changes, **dict.fromkeys(reset or [])})
        if user is None:
            return {"saved": False, "warning": NOT_SAVED, **new.model_dump()}
        await store.put_settings(user.id, new)
        return {"saved": True, **new.model_dump()}

    @mcp.tool(app=AppConfig(resource_uri=THEME_EDITOR_APP_URI), annotations={"readOnlyHint": True})
    async def open_theme_editor(session_key: OptionalSessionKey = None) -> dict[str, Any]:
        """Show the theme editor: the user makes their own colour theme (theme custom)
        from a built-in one: base colours, fonts, font size, spacing (compact or roomy),
        corners, borders and shadows, seen live; download and upload as theme.json.
        Kept in the user's settings (custom_theme, set_user_settings), with a login. In
        clients without MCP Apps this returns the session (or the state to start from)."""
        return await opened(session_key)

    app_html(THEME_EDITOR_APP_URI, "Theme editor", "theme-editor-app.html")
