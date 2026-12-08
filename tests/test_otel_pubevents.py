from conftest import PLONE_OBSERVABILITY_FUNCTIONAL_TESTING
from ZPublisher.pubevents import PubAfterTraversal
from ZPublisher.pubevents import PubFailure
from ZPublisher.pubevents import PubStart
from ZPublisher.pubevents import PubSuccess

import pytest
import unittest


class FakeRequest:
    """Minimal request: pubevents need .environ and .get()."""

    def __init__(self, path="/foo", environ=None, published=None):
        self.environ = {} if environ is None else environ
        self._data = {"PATH_INFO": path}
        if published is not None:
            self._data["PUBLISHED"] = published

    def get(self, key, default=None):
        return self._data.get(key, default)


def test_successful_publish_emits_span(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.observability.otel import pubevents

    req = FakeRequest("/news")
    pubevents.on_pub_start(PubStart(req))
    pubevents.on_after_traversal(PubAfterTraversal(req))
    pubevents.on_pub_success(PubSuccess(req))

    spans = span_exporter.get_finished_spans()
    names = [s.name for s in spans]
    assert "ZPublisher.publish" in names
    publish = next(s for s in spans if s.name == "ZPublisher.publish")
    assert publish.attributes["url.path"] == "/news"
    assert publish.status.status_code.name in ("OK", "UNSET")


def test_failed_publish_marks_span_error(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.observability.otel import pubevents

    req = FakeRequest("/boom")
    pubevents.on_pub_start(PubStart(req))
    try:
        raise ValueError("kaboom")
    except ValueError:
        import sys

        pubevents.on_pub_failure(PubFailure(req, sys.exc_info(), False))

    spans = span_exporter.get_finished_spans()
    publish = next(s for s in spans if s.name == "ZPublisher.publish")
    assert publish.status.status_code.name == "ERROR"


def test_publish_noop_when_disabled(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "0")
    from plone.observability.otel import pubevents

    req = FakeRequest("/x")
    pubevents.on_pub_start(PubStart(req))
    pubevents.on_pub_success(PubSuccess(req))
    assert span_exporter.get_finished_spans() == ()


def test_excluded_path_emits_no_publish_span(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.observability.otel import pubevents

    req = FakeRequest("/Plone/@@metrics")
    pubevents.on_pub_start(PubStart(req))
    pubevents.on_after_traversal(PubAfterTraversal(req))
    pubevents.on_pub_success(PubSuccess(req))
    assert span_exporter.get_finished_spans() == ()


def test_excluded_path_marks_suppressed_during_request(monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.observability.otel import exclusions
    from plone.observability.otel import pubevents

    req = FakeRequest("/@@metrics")
    pubevents.on_pub_start(PubStart(req))
    try:
        # subscribers running during the request see suppression
        assert exclusions.is_suppressed() is True
    finally:
        pubevents.on_pub_success(PubSuccess(req))
    # context restored after the request
    assert exclusions.is_suppressed() is False


def _auth_user(monkeypatch, name="alice", uid="alice-id"):
    from plone.observability import auth

    class _User:
        def getUserName(self):
            return name

        def getId(self):
            return uid

    class _SM:
        def getUser(self):
            return _User()

    monkeypatch.setattr(auth, "getSecurityManager", lambda: _SM())


def test_span_sets_authenticated_attribute(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    monkeypatch.delenv("PLONE_OBSERVABILITY_OTEL_USER_ID", raising=False)
    _auth_user(monkeypatch)
    from plone.observability.otel import pubevents

    req = FakeRequest("/x")
    pubevents.on_pub_start(PubStart(req))
    pubevents.on_pub_success(PubSuccess(req))

    span = next(
        s for s in span_exporter.get_finished_spans() if s.name == "ZPublisher.publish"
    )
    assert span.attributes["enduser.authenticated"] is True
    assert "enduser.id" not in span.attributes  # opt-in is off


def test_span_includes_user_id_when_opted_in(span_exporter, monkeypatch):
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_USER_ID", "1")
    _auth_user(monkeypatch)
    from plone.observability.otel import pubevents

    req = FakeRequest("/x")
    pubevents.on_pub_start(PubStart(req))
    pubevents.on_pub_success(PubSuccess(req))

    span = next(
        s for s in span_exporter.get_finished_spans() if s.name == "ZPublisher.publish"
    )
    assert span.attributes["enduser.id"] == "alice-id"


# Views as the ZCML directives generate them: the registered name on the class.
SearchView = type("SearchView", (), {"__name__": "search"})
SearchGet = type("SearchGet", (), {"__name__": "GET_application_json_@search"})
ContentGet = type("ContentGet", (), {"__name__": "GET_application_json_"})


class ImageScale:
    """Like plone.namedfile's: the instance names itself after a UID."""

    def __init__(self):
        self.__name__ = "0f1e2d3c4b5a69788796a5b4c3d2e1f0.png"

    def index_html(self):
        return b""


def test_route_of_a_browser_view():
    from plone.observability.otel.pubevents import published_route

    assert published_route(SearchView()) == "@@search"


def test_route_of_a_rest_service():
    from plone.observability.otel.pubevents import published_route

    assert published_route(SearchGet()) == "@search"


def test_route_of_the_unnamed_content_service_is_its_class():
    from plone.observability.otel.pubevents import published_route

    assert published_route(ContentGet()) == "ContentGet"


def test_route_never_uses_the_instance_name():
    from plone.observability.otel.pubevents import published_route

    assert published_route(ImageScale()) == "ImageScale"


def test_route_of_a_published_method_is_its_object():
    from plone.observability.otel.pubevents import published_route

    assert published_route(ImageScale().index_html) == "ImageScale"


def test_route_of_a_location_without_registered_name():
    from plone.observability.otel.pubevents import published_route
    from zope.location import Location

    # Location defines __name__ = None on its class.
    published = type("Scale2", (Location,), {})()
    assert published_route(published) == "Scale2"


def test_route_of_a_five_resource_has_no_number():
    from plone.observability.otel.pubevents import published_route
    from zope.location import Location

    # Five numbers the classes it generates for resources in ZCML load order.
    resource = type(
        "FileResource9",
        (Location,),
        {"__module__": "Products.Five.browser.metaconfigure"},
    )()
    assert published_route(resource) == "FileResource"


def test_route_of_an_acquisition_wrapped_object():
    from Acquisition import Implicit
    from plone.observability.otel.pubevents import published_route

    class Parent(Implicit):
        pass

    class FSImage(Implicit):
        def index_html(self):
            return b""

    image = FSImage().__of__(Parent())
    assert published_route(image) == "FSImage"
    assert published_route(image.index_html) == "FSImage"


def test_root_span_is_named_after_the_published_view(span_exporter, monkeypatch):
    # The WSGI filter keeps its span in the environ, Zope's request holds a copy
    # of that environ, and the after-traversal subscriber renames the span.
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.observability.otel import pubevents
    from plone.observability.otel.wsgi import make_filter

    def zope(environ, start_response):
        req = FakeRequest("/Plone/@@search", environ=dict(environ))
        pubevents.on_pub_start(PubStart(req))
        req._data["PUBLISHED"] = SearchView()
        pubevents.on_after_traversal(PubAfterTraversal(req))
        pubevents.on_pub_success(PubSuccess(req))
        start_response("200 OK", [("Content-Type", "text/plain")])
        return [b"ok"]

    environ = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": "/Plone/@@search",
        "SERVER_NAME": "localhost",
        "SERVER_PORT": "80",
        "wsgi.url_scheme": "http",
    }
    b"".join(make_filter(zope, {})(environ, lambda status, headers, exc=None: None))
    server = next(
        s for s in span_exporter.get_finished_spans() if s.kind.name == "SERVER"
    )
    assert server.name == "GET @@search"
    assert server.attributes["http.route"] == "@@search"


def test_after_traversal_without_wsgi_filter(span_exporter, monkeypatch):
    # No WSGI filter, no root span to rename: the publish span is still attributed.
    monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
    from plone.observability.otel import pubevents

    req = FakeRequest("/Plone/@@search", published=SearchView())
    pubevents.on_pub_start(PubStart(req))
    pubevents.on_after_traversal(PubAfterTraversal(req))
    pubevents.on_pub_success(PubSuccess(req))

    (publish,) = span_exporter.get_finished_spans()
    assert publish.attributes["url.path"] == "/Plone/@@search"
    assert publish.attributes["plone.published"] == "SearchView"


class TestRootSpanThroughThePublisher(unittest.TestCase):
    """The root span name of requests that go through the real Zope publisher.

    The route depends on how Five names the classes it generates: a change there
    shows here rather than on dashboards.
    """

    layer = PLONE_OBSERVABILITY_FUNCTIONAL_TESTING

    @pytest.fixture(autouse=True)
    def _tracing(self, span_exporter, monkeypatch):
        monkeypatch.setenv("PLONE_OBSERVABILITY_OTEL_ENABLED", "1")
        self.span_exporter = span_exporter

    def _server_span(self, path):
        from plone.observability.otel.wsgi import make_filter
        from plone.testing.zope import Browser

        browser = Browser(self.layer["app"])
        browser.raiseHttpErrors = False
        # The filter wraps Zope, as in the pipeline of zope.ini.
        browser.testapp.app = make_filter(browser.testapp.app, {})
        browser.open(self.layer["portal"].absolute_url() + path)
        return next(
            s
            for s in self.span_exporter.get_finished_spans()
            if s.kind.name == "SERVER"
        )

    def test_browser_view(self):
        span = self._server_span("/@@search")
        assert span.name == "GET @@search"
        assert span.attributes["http.route"] == "@@search"

    def test_resource(self):
        span = self._server_span("/++resource++plone-logo.svg")
        assert span.name == "GET FileResource"

    def test_not_found_keeps_the_method_alone(self):
        span = self._server_span("/no-such-page")
        assert span.name == "GET"
        assert "http.route" not in span.attributes
