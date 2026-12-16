"""Tests for otel/rendering.py — viewlet/portlet render spans."""

from conftest import PLONE_OBSERVABILITY_FUNCTIONAL_TESTING
from zope.interface import alsoProvides
from zope.interface import Interface

import pytest
import unittest


class _Conn:
    def __init__(self, loads=0, stores=0):
        self.loads = loads
        self.stores = stores

    def getTransferCounts(self, clear=False):
        return (self.loads, self.stores)


class _App:
    def __init__(self, jar):
        self._p_jar = jar


class _Req:
    def __init__(self, conn):
        self.PARENTS = [_App(conn)]


class _Viewlet:
    def __init__(self, name, html, conn=None, loads=0):
        self.__name__ = name
        self._html = html
        self._conn = conn
        self._loads = loads

    def render(self):
        if self._conn is not None:
            self._conn.loads += self._loads
        return self._html


@pytest.fixture(autouse=True)
def _unregister_after():
    yield
    from plone.observability.otel import rendering

    rendering.unregister()


def _make_manager(viewlets, request, name="plone.portalheader", head_iface=None):
    from zope.viewlet.manager import ViewletManagerBase

    class _FakeManager(ViewletManagerBase):
        def __init__(self):
            self.viewlets = viewlets
            self.request = request
            self.__name__ = name
            self.template = None

    mgr = _FakeManager()
    if head_iface is not None:
        alsoProvides(mgr, head_iface)
    return mgr


def test_viewlet_manager_and_viewlet_spans(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.observability.otel import rendering

    rendering.register()
    req = _Req(_Conn())
    mgr = _make_manager(
        [_Viewlet("plone.logo", "<a/>"), _Viewlet("plone.searchbox", "<form/>")],
        req,
        name="plone.portalheader",
    )
    out = mgr.render()

    assert out == "<a/>\n<form/>"  # original join preserved
    spans = {s.name: s for s in span_exporter.get_finished_spans()}
    assert "viewletmanager plone.portalheader" in spans
    assert "viewlet plone.logo" in spans
    assert "viewlet plone.searchbox" in spans
    mgr_span = spans["viewletmanager plone.portalheader"]
    assert mgr_span.attributes["plone.viewletmanager.name"] == "plone.portalheader"
    assert mgr_span.attributes["plone.viewlet.count"] == 2
    # viewlet nests under manager
    child = spans["viewlet plone.logo"]
    assert child.parent is not None
    assert child.parent.span_id == mgr_span.context.span_id


def test_head_manager_has_no_viewlet_spans(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.app.layout.viewlets.interfaces import IHtmlHead
    from plone.observability.otel import rendering

    rendering.register()
    req = _Req(_Conn())
    mgr = _make_manager(
        [_Viewlet("plone.charset", "<meta/>")],
        req,
        name="plone.htmlhead",
        head_iface=IHtmlHead,
    )
    mgr.render()

    names = [s.name for s in span_exporter.get_finished_spans()]
    assert "viewletmanager plone.htmlhead" in names
    assert not any(n.startswith("viewlet ") for n in names)


def test_viewlet_span_carries_zodb_counts(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.observability.otel import rendering

    rendering.register()
    conn = _Conn()
    req = _Req(conn)
    mgr = _make_manager(
        [_Viewlet("plone.navigation", "<nav/>", conn=conn, loads=7)], req
    )
    mgr.render()

    span = next(
        s
        for s in span_exporter.get_finished_spans()
        if s.name == "viewlet plone.navigation"
    )
    assert span.attributes["plone.zodb.objects_loaded"] == 7


def test_optout_disables_render_spans(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_RENDER", "0")
    from plone.observability.otel import rendering

    rendering.register()
    req = _Req(_Conn())
    mgr = _make_manager([_Viewlet("plone.logo", "<a/>")], req)
    assert mgr.render() == "<a/>"
    assert span_exporter.get_finished_spans() == ()


def test_register_idempotent_and_unregister_restores():
    from plone.app.viewletmanager.manager import BaseOrderedViewletManager
    from plone.observability.otel import rendering
    from zope.viewlet.manager import ViewletManagerBase

    original = ViewletManagerBase.render
    original_ordered = BaseOrderedViewletManager.render
    rendering.register()
    rendering.register()  # idempotent
    assert ViewletManagerBase.render is not original
    assert BaseOrderedViewletManager.render is not original_ordered
    rendering.unregister()
    assert ViewletManagerBase.render is original
    assert BaseOrderedViewletManager.render is original_ordered


class _IPlonePortalHeader(Interface):
    pass


class _BrokenViewlet(_Viewlet):
    def render(self):
        raise ValueError("boom")


def _make_plone_manager(base, viewlets, request, name="plone.portalheader"):
    """A manager built as ``browser:viewletManager class="…"`` builds it."""
    from zope.viewlet.manager import ViewletManager

    cls = ViewletManager(name, _IPlonePortalHeader, bases=(base,))
    mgr = cls(None, request, None)
    mgr.viewlets = viewlets
    return mgr


def _ordered_manager_classes():
    from plone.app.viewletmanager.manager import BaseOrderedViewletManager
    from plone.app.viewletmanager.manager import OrderedViewletManager

    return [OrderedViewletManager, BaseOrderedViewletManager]


@pytest.mark.parametrize(
    "base", _ordered_manager_classes(), ids=lambda cls: cls.__name__
)
def test_plone_viewlet_manager_spans(span_exporter, monkeypatch, base):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.observability.otel import rendering

    rendering.register()
    mgr = _make_plone_manager(
        base,
        [_Viewlet("plone.logo", "<a/>"), _Viewlet("plone.searchbox", "<form/>")],
        _Req(_Conn()),
    )
    out = mgr.render()

    assert out == "<a/>\n<form/>"
    finished = span_exporter.get_finished_spans()
    manager_spans = [s for s in finished if s.name.startswith("viewletmanager ")]
    assert [s.name for s in manager_spans] == ["viewletmanager plone.portalheader"]
    mgr_span = manager_spans[0]
    assert mgr_span.attributes["plone.viewlet.count"] == 2
    spans = {s.name: s for s in finished}
    for name in ("viewlet plone.logo", "viewlet plone.searchbox"):
        assert spans[name].parent.span_id == mgr_span.context.span_id


def test_broken_viewlet_gives_an_error_span(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from opentelemetry.trace import StatusCode
    from plone.app.viewletmanager.manager import OrderedViewletManager
    from plone.observability.otel import rendering

    rendering.register()
    mgr = _make_plone_manager(
        OrderedViewletManager,
        [_BrokenViewlet("plone.broken", ""), _Viewlet("plone.logo", "<a/>")],
        _Req(_Conn()),
    )
    out = mgr.render()

    assert out == "error while rendering plone.broken\n\n<a/>"
    spans = {s.name: s for s in span_exporter.get_finished_spans()}
    assert spans["viewlet plone.broken"].status.status_code is StatusCode.ERROR
    assert spans["viewlet plone.logo"].status.status_code is not StatusCode.ERROR


class _PortletRenderer:
    def __init__(self, html, conn=None, loads=0):
        self._html = html
        self._conn = conn
        self._loads = loads

    def render(self):
        if self._conn is not None:
            self._conn.loads += self._loads
        return self._html


def _make_portlet_manager(portlets, request, column="plone.leftcolumn"):
    from plone.portlets.manager import PortletManagerRenderer

    class _Mgr:
        __name__ = column

    class _FakePortletRenderer(PortletManagerRenderer):
        def __init__(self):
            self.request = request
            self.manager = _Mgr()
            self.template = None
            self._portlets = portlets
            # PortletManagerRenderer.render() guards on this name-mangled flag
            self._PortletManagerRenderer__updated = True

        def portletsToShow(self):
            return self._portlets

    return _FakePortletRenderer()


def test_portlet_column_and_portlet_spans(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.observability.otel import rendering

    rendering.register()
    conn = _Conn()
    req = _Req(conn)
    mgr = _make_portlet_manager(
        [
            {
                "name": "navigation",
                "renderer": _PortletRenderer("<nav/>", conn=conn, loads=5),
            },
            {"name": "recent", "renderer": _PortletRenderer("<ul/>")},
        ],
        req,
    )
    out = mgr.render()

    assert out == "<nav/>\n<ul/>"
    spans = {s.name: s for s in span_exporter.get_finished_spans()}
    assert (
        spans["portletcolumn plone.leftcolumn"].attributes["plone.portletmanager.name"]
        == "plone.leftcolumn"
    )
    assert "portlet navigation" in spans
    assert spans["portlet navigation"].attributes["plone.zodb.objects_loaded"] == 5
    assert (
        spans["portlet navigation"].parent.span_id
        == spans["portletcolumn plone.leftcolumn"].context.span_id
    )


class TestViewletSpansOnAPlonePage(unittest.TestCase):
    """The viewlet managers that Plone really registers emit their spans."""

    layer = PLONE_OBSERVABILITY_FUNCTIONAL_TESTING

    @pytest.fixture(autouse=True)
    def _tracing(self, span_exporter, monkeypatch):
        monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
        self.span_exporter = span_exporter

    def test_front_page(self):
        from plone.observability.otel import rendering
        from plone.testing.zope import Browser

        rendering.register()
        Browser(self.layer["app"]).open(self.layer["portal"].absolute_url())

        spans = {s.name: s for s in self.span_exporter.get_finished_spans()}
        header = spans["viewletmanager plone.portalheader"]
        assert spans["viewlet plone.logo"].parent.span_id == header.context.span_id
        # A head manager: its span, without a child span per viewlet.
        assert "viewletmanager plone.htmlhead" in spans
