"""User settings: stored per logged-in user, nothing for the visitor."""

import pytest
from fastmcp.exceptions import ToolError


async def call(c, tool, **args):
    return (await c.call_tool(tool, args)).structured_content


async def test_settings_per_user(client, as_user):
    as_user("alice")
    assert await call(client, "get_user_settings") == {
        "saved": True, "locale": None, "theme": None, "mode": None, "chat_theme": None,
        "custom_theme": None,
    }  # fmt: skip
    r = await call(client, "set_user_settings", locale="de", theme="rose", mode="dark", chat_theme=False)
    assert r["saved"] and r["theme"] == "rose"
    r = await call(client, "set_user_settings", mode="light")  # the others stay
    assert (r["locale"], r["theme"], r["mode"], r["chat_theme"]) == ("de", "rose", "light", False)
    r = await call(client, "set_user_settings", reset=["theme", "chat_theme"])
    assert r["theme"] is None and r["chat_theme"] is None and r["locale"] == "de"
    as_user("bob")
    assert (await call(client, "get_user_settings"))["locale"] is None
    as_user("alice")
    assert (await call(client, "get_user_settings"))["mode"] == "light"


async def test_custom_theme(client, as_user):
    as_user("alice")
    theme = {"base": "rose", "colors": {"primary": "#3b82f6"}, "spacing": 0.2, "shadow": "none"}
    r = await call(client, "set_user_settings", theme="custom", custom_theme=theme)
    assert r["theme"] == "custom"
    assert r["custom_theme"]["colors"]["primary"] == "#3b82f6"
    assert r["custom_theme"]["spacing"] == 0.2 and r["custom_theme"]["radius_base"] is None
    r = await call(client, "set_user_settings", theme="mint")  # the custom theme stays
    assert r["theme"] == "mint" and r["custom_theme"]["base"] == "rose"
    r = await call(client, "set_user_settings", reset=["custom_theme"])
    assert r["custom_theme"] is None


@pytest.mark.parametrize(
    "bad",
    [
        {"base": "neon"},
        {"base": "rose", "extra": 1},
        {"base": "rose", "colors": {"primary": "blue"}},
        {"base": "rose", "spacing": 2},
        {"base": "rose", "font_base": "x; } body { display: none"},
    ],
)
async def test_bad_custom_themes_are_refused(client, as_user, bad):
    as_user("alice")
    with pytest.raises(ToolError):
        await call(client, "set_user_settings", custom_theme=bad)


async def test_theme_editor_app(client):
    tools = {t.name: t for t in await client.list_tools()}
    assert tools["open_theme_editor"].meta["ui"]["resourceUri"] == "ui://anyfield/theme-editor.html"
    assert (await call(client, "open_theme_editor"))["key"] is None


async def test_the_visitor_saves_nothing(client, as_user):
    as_user(None)
    r = await call(client, "set_user_settings", locale="fr")
    assert r["saved"] is False and "Not saved" in r["warning"]
    assert (await call(client, "get_user_settings"))["locale"] is None


async def test_unknown_values_are_refused(client, as_user):
    as_user("alice")
    with pytest.raises(ToolError):
        await call(client, "set_user_settings", theme="neon")
    with pytest.raises(ToolError):
        await call(client, "set_user_settings", locale="pt")


async def test_app_tools_take_no_locale_anymore(client):
    for t in await client.list_tools():
        assert "locale" not in t.input_schema.get("properties", {}) or t.name == "set_user_settings", t.name
