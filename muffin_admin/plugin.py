"""Setup the plugin."""

from __future__ import annotations

from importlib import metadata
from inspect import isclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, ClassVar, ParamSpec, TypeVar, cast, overload

from muffin import Application, Request, ResponseError, ResponseFile, ResponseRedirect
from muffin.plugins import BasePlugin
from muffin_rest.api import API

from muffin_admin.utils import deepmerge

from .handler import AdminHandler

if TYPE_CHECKING:
    from collections.abc import Awaitable

    from muffin_rest.types import TAuth

P = ParamSpec("P")
TAdminHandler = TypeVar("TAdminHandler", bound=AdminHandler)

PACKAGE_DIR: Path = Path(__file__).parent
TEMPLATE: str = (PACKAGE_DIR / "admin.html").read_text()
VERSION = metadata.version("muffin-admin")


async def page404(_: Request) -> ResponseError:
    """Default 404 for authorization methods."""
    return ResponseError.NOT_FOUND()


class Plugin(BasePlugin):
    """Admin interface for Muffin Framework."""

    name = "admin"
    defaults: ClassVar = {
        "prefix": "/admin",
        "title": "Muffin-Admin",
        "main_js_url": "{prefix}/main.js?v={version}",
        "custom_js_url": "",
        "custom_css_url": "",
        "login_url": None,
        "logout_url": None,
        "menu_sort": True,
        "auth_storage": "localstorage",  # localstorage|cookies
        "auth_storage_name": "muffin_admin_auth",
        "app_bar_links": [
            {"url": "/", "icon": "Home", "title": "Home"},
        ],
        "app_bar_color": None,
        "mutation_mode": "optimistic",
        "theme": None,
        "help": None,
        "locales": None,
        "secret": None,
    }

    def __init__(self, app: Application | None = None, **kwargs):
        self.api: API = API()
        self.auth: dict = {}
        self.handlers: list[type[AdminHandler]] = []
        self.__login__ = self.__ident__ = cast("TAuth", page404)
        self.__dashboard__: TAuth | None = None
        super(Plugin, self).__init__(app, **kwargs)

    def setup(self, app: Application, *, name: str | None = None, **options) -> bool:  # noqa: C901
        """Initialize the application."""
        if not super().setup(app, name=name, **options):
            return False

        self.cfg.update(prefix=self.cfg.prefix.rstrip("/"))
        self.api.setup(app, prefix=f"{self.cfg.prefix}/api", openapi=False)

        self.auth["storage"] = self.cfg.auth_storage
        self.auth["storageName"] = self.cfg.auth_storage_name
        self.auth["loginURL"] = self.cfg.login_url
        self.auth["logoutURL"] = self.cfg.logout_url

        custom_css = self.cfg.custom_css_url
        custom_js = self.cfg.custom_js_url
        login_url = self.cfg.login_url
        prefix = self.cfg.prefix
        title = self.cfg.title
        api = self.api

        async def check_request(request):
            """Authorization."""
            if self.cfg.auth_storage != "cookies":
                return

            authorize = api.authorize
            if authorize is None:
                return

            if not await authorize(request):
                raise ResponseRedirect(login_url or "/")

        @app.route(f"/{prefix.lstrip('/')}")
        async def render_admin(request):
            """Render admin page."""
            await check_request(request)

            return TEMPLATE.format(
                prefix=prefix,
                title=title,
                main_js_url=self.cfg.main_js_url.format(prefix=prefix, version=VERSION),
                custom_js=f'<script src="{custom_js}"></script>' if custom_js else "",
                custom_css=f'<link rel="stylesheet" href="{custom_css}" />' if custom_css else "",
            )

        @app.route(f"{prefix}/ra.json")
        async def ra(request):
            await check_request(request)

            data = self.to_ra()
            if self.__dashboard__:
                data["dashboard"] = await self.__dashboard__(request)

            return data

        @app.route(f"{prefix}/main.js")
        async def render_admin_static(_):
            return ResponseFile(PACKAGE_DIR / "main.js")

        @app.route(f"{prefix}/login")
        async def login(request):
            return await self.__login__(request)

        @app.route(f"{prefix}/ident")
        async def ident(request):
            return await self.__ident__(request)

        return True

    @overload
    def route(self, path: type[TAdminHandler], /) -> type[TAdminHandler]: ...
    @overload
    def route(
        self, path: str, *paths: str, **params: Any
    ) -> Callable[[Callable[P, Awaitable[Any]]], Callable[P, Awaitable[Any]]]: ...
    def route(self, path: Any, *paths: str, **params: Any) -> Any:
        """Route an handler."""
        if not isinstance(path, str):
            self.register_handler(path)
            return self.api.route(path)

        paths = (path, *paths)

        def wrapper(cb: Callable[..., Awaitable[Any]]) -> Any:
            self.register_handler(cb)
            return self.api.route(*paths, **params)(cb)

        return wrapper

    def register_handler(self, handler: Any):
        """Register an handler."""
        if isclass(handler) and issubclass(handler, AdminHandler):
            self.handlers.append(handler)

    # Authorization flow
    # ------------------

    def check_auth(self, fn: TAuth) -> TAuth:
        """Register a function to authorize current user."""
        self.auth["required"] = True
        self.api.authorize = fn
        return fn

    def login(self, fn: TAuth) -> TAuth:
        """Register a function to login current user."""
        self.auth["authorizeURL"] = f"{self.cfg.prefix}/login"
        self.__login__ = fn
        return fn

    def dashboard(self, fn: TAuth) -> TAuth:
        """Register a function to render dashboard."""
        self.__dashboard__ = fn
        return fn

    def get_identity(self, fn: TAuth) -> TAuth:
        """Register a function to identificate current user.

        User data: {id, fullName, avatar}
        """
        self.auth["identityURL"] = f"{self.cfg.prefix}/ident"
        self.__ident__ = fn
        return fn

    # Serialize to react-admin
    # -------------------------

    def to_ra(self) -> dict[str, Any]:
        """Prepare params for react-admin."""
        handlers = self.handlers
        cfg = self.cfg
        if cfg.menu_sort:
            handlers = sorted(handlers, key=lambda r: (1000000 - r.meta.ra_order, r.meta.name))

        locales = cfg.locales or {}
        for res in handlers:
            deepmerge(locales, res.meta.locales or {})

        return {
            "apiUrl": f"{cfg.prefix}/api",
            "auth": self.auth,
            "adminProps": {
                "title": cfg.title,
                "disableTelemetry": True,
                "mutationMode": cfg.mutation_mode,
                "theme": cfg.theme,
            },
            "appBarLinks": cfg.app_bar_links,
            "appBarColor": cfg.app_bar_color,
            "version": VERSION,
            "help": cfg.help,
            "resources": [res.to_ra() for res in handlers],
            "locales": locales,
        }
