from muffin_rest import APIError

from muffin_admin import AdminHandler, Plugin
from muffin_admin.plugin import VERSION


async def test_plugin(app):
    assert app

    admin = Plugin(app)
    assert admin

    data = admin.to_ra()
    assert data["apiUrl"]
    assert data["auth"] == {
        "storage": "localstorage",
        "storageName": "muffin_admin_auth",
        "logoutURL": None,
        "loginURL": None,
    }


async def test_basic_files(app, client):
    Plugin(app)

    res = await client.get("/admin")
    assert res.status_code == 200
    text = await res.text()
    assert "Muffin-Admin Admin UI" in text

    res = await client.get("/admin/main.js")
    assert res.status_code == 200
    text = await res.text()
    assert "muffin-admin js files" in text


async def test_main_js_version(app, client):
    Plugin(app)

    res = await client.get("/admin")
    assert res.status_code == 200
    text = await res.text()
    assert f"/admin/main.js?v={VERSION}" in text


async def test_custom_assets_order(app, client):
    Plugin(app, custom_js_url="/static/admin-extra.js", custom_css_url="/static/admin.css")

    res = await client.get("/admin")
    assert res.status_code == 200
    text = await res.text()

    # The custom script has to load after the bundle and before the inline initAdmin call
    assert text.index("/admin/main.js") < text.index("/static/admin-extra.js")
    assert text.index("/static/admin-extra.js") < text.index("initAdmin('/admin')")


async def test_root_prefix(app, client):
    admin = Plugin(app, prefix="/")
    assert admin

    res = await client.get("/")
    assert res.status_code == 200
    text = await res.text()
    assert "Muffin-Admin Admin UI" in text

    res = await client.get("/main.js")
    assert res.status_code == 200
    text = await res.text()
    assert "muffin-admin js files" in text


async def test_auth(app, client):
    admin = Plugin(app)

    res = await client.get("/admin/login")
    assert res.status_code == 404

    res = await client.get("/admin/ident")
    assert res.status_code == 404

    # Setup fake authorization process
    # --------------------------------

    @admin.check_auth
    async def authorize(request):
        auth = request.headers.get("authorization")
        if not auth:
            raise APIError.FORBIDDEN()

        return auth

    @admin.get_identity
    async def ident(request):
        user = request.headers.get("authorization")
        return {"id": user, "fullName": f"User-{user}"}

    @admin.login
    async def login(request):
        data = await request.data()
        return data.get("username", False)

    auth = admin.to_ra()["auth"]
    assert auth
    assert auth == {
        "authorizeURL": "/admin/login",
        "identityURL": "/admin/ident",
        "loginURL": None,
        "logoutURL": None,
        "required": True,
        "storage": "localstorage",
        "storageName": "muffin_admin_auth",
    }

    res = await client.get("/admin/login", data={"username": "user", "password": "pass"})
    assert res.status_code == 200
    assert await res.text() == "user"

    res = await client.get("/admin/ident", headers={"authorization": "user"})
    assert res.status_code == 200
    assert await res.json() == {"id": "user", "fullName": "User-user"}

    res = await client.get("/admin")
    assert res.status_code == 200
    assert "Muffin-Admin Admin UI" in await res.text()


async def test_auth_cookies_applies(app, client):
    admin = Plugin(app, auth_storage="cookies")

    @admin.check_auth
    async def authorize(request):
        auth = request.headers.get("authorization")
        if not auth:
            raise APIError.FORBIDDEN()

        return auth

    res = await client.get("/admin")
    assert res.status_code == 403

    res = await client.get("/admin/ra.json")
    assert res.status_code == 403

    res = await client.get("/admin", headers={"authorization": "user"})
    assert res.status_code == 200
    assert "Muffin-Admin Admin UI" in await res.text()

    res = await client.get("/admin/ra.json", headers={"authorization": "user"})
    assert res.status_code == 200


async def test_setup_disabled(app, client):
    admin = Plugin()

    @admin.route
    class BaseHandler(AdminHandler):
        class Meta(AdminHandler.Meta):
            name = "base"

    assert admin.setup(app, disabled=True) is False
    assert "admin" not in app.plugins

    assert (await client.get("/admin")).status_code == 404
    assert (await client.get("/admin/ra.json")).status_code == 404
    assert (await client.get("/admin/main.js")).status_code == 404
    assert (await client.get("/admin/api/base")).status_code == 404


async def test_setup_enabled(app, client):
    admin = Plugin()
    assert admin.setup(app) is True
    assert app.plugins["admin"] is admin
    assert (await client.get("/admin")).status_code == 200


async def test_dashboard(app, client):
    admin = Plugin(app)

    @admin.dashboard
    async def dashboard(request):
        """Render admin dashboard cards."""
        return [
            {"name": "application config", "value": {k: str(v) for k, v in app.cfg}},
            {"name": "request headers", "value": dict(request.headers)},
        ]

    res = await client.get("/admin/ra.json")
    assert res.status_code == 200
    data = await res.json()
    assert data["dashboard"]
    assert data["dashboard"][0]["name"] == "application config"
    assert data["dashboard"][1]["name"] == "request headers"


async def test_custom_assets_are_quoted(app, client):
    """Query strings in custom asset URLs must survive the template."""
    Plugin(app, custom_js_url="/static/admin.js?v=2", custom_css_url="/static/admin.css?v=2")

    res = await client.get("/admin")
    text = await res.text()

    assert 'src="/static/admin.js?v=2"' in text
    assert 'href="/static/admin.css?v=2"' in text
