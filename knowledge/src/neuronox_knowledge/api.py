"""Read-only REST API (pure WSGI, stdlib only).

No authentication here by design: Neuronox Core owns auth. Bind to localhost / private network.
Only approved knowledge is ever returned; unapproved sources are indistinguishable from unknown ones.
"""
import json
import re
from urllib.parse import parse_qs

from . import __version__
from .errors import NotFound
from .library import FILTERS, KnowledgeLibrary

API_PREFIX = "/v1"


def _int(params, key, default):
    raw = params.get(key, [None])[0]
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"'{key}' must be an integer")


def _filters(params):
    return {k: params[k][0] for k in FILTERS if k in params and params[k][0] != ""}


def h_health(lib, params, **_):
    return {"status": "ok", "version": __version__, **lib.stats()}


def h_search(lib, params, **_):
    q = params.get("q", [""])[0]
    return lib.search(q, limit=_int(params, "limit", 10), offset=_int(params, "offset", 0), **_filters(params))


def h_sources(lib, params, **_):
    return {"sources": lib.list_sources(limit=_int(params, "limit", 100), offset=_int(params, "offset", 0), **_filters(params))}


def h_source(lib, params, source_id, **_):
    return lib.get_source(source_id)


def h_page(lib, params, source_id, page_no, **_):
    return lib.get_page(source_id, page_no)


def h_taxonomy(lib, params, **_):
    return lib.taxonomy()


def h_openapi(lib, params, **_):
    return build_openapi()


ROUTES = [
    # (pattern, handler, summary, query params)
    (r"^/health$", h_health, "Service health and aggregate counts", []),
    (r"^/search$", h_search, "Search approved knowledge (page-level citations)", ["q", "limit", "offset", *FILTERS]),
    (r"^/sources$", h_sources, "List approved sources", ["limit", "offset", *FILTERS]),
    (r"^/sources/(?P<source_id>[a-z0-9][a-z0-9_-]*)$", h_source, "Get one approved source", []),
    (r"^/sources/(?P<source_id>[a-z0-9][a-z0-9_-]*)/pages/(?P<page_no>\d+)$", h_page, "Get one page with citation", []),
    (r"^/taxonomy$", h_taxonomy, "Countries, professions, classifications", []),
    (r"^/openapi\.json$", h_openapi, "OpenAPI description", []),
]


def _path_template(pattern):
    return re.sub(r"\(\?P<(\w+)>[^)]*\)", r"{\1}", pattern.strip("^$")).replace("\\.", ".")


def build_openapi():
    paths = {}
    for pattern, _fn, summary, qparams in ROUTES:
        tpl = _path_template(pattern)
        params = [{"name": n, "in": "path", "required": True, "schema": {"type": "string"}}
                  for n in re.findall(r"\{(\w+)\}", tpl)]
        params += [{"name": q, "in": "query", "required": q == "q", "schema": {"type": "string"}} for q in qparams]
        paths[API_PREFIX + tpl] = {"get": {"summary": summary, "parameters": params,
                                           "responses": {"200": {"description": "OK"},
                                                         "400": {"description": "Bad request"},
                                                         "404": {"description": "Not found / not approved"}}}}
    return {"openapi": "3.0.3",
            "info": {"title": "Neuronox Medical Knowledge Library API", "version": __version__,
                     "description": "Read-only. Returns only sources that passed source, licence and clinical review gates."},
            "paths": paths}


def _respond(start_response, status, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    start_response(status, [("Content-Type", "application/json; charset=utf-8"),
                            ("Content-Length", str(len(body))), ("Cache-Control", "no-store")])
    return [body]


def _error(start_response, status, code, message):
    return _respond(start_response, status, {"error": {"code": code, "message": message}})


def create_app(library: KnowledgeLibrary):
    def app(environ, start_response):
        method = environ.get("REQUEST_METHOD", "GET")
        path = environ.get("PATH_INFO", "")
        if method != "GET":
            return _error(start_response, "405 Method Not Allowed", "method_not_allowed", "read-only API")
        if not path.startswith(API_PREFIX):
            return _error(start_response, "404 Not Found", "not_found", "unknown path")
        sub = path[len(API_PREFIX):]
        params = parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True)
        for pattern, fn, _s, _q in ROUTES:
            m = re.match(pattern, sub)
            if not m:
                continue
            try:
                return _respond(start_response, "200 OK", fn(library, params, **m.groupdict()))
            except NotFound as exc:
                return _error(start_response, "404 Not Found", "not_found", str(exc))
            except ValueError as exc:
                return _error(start_response, "400 Bad Request", "bad_request", str(exc))
            except Exception:  # never leak internals
                return _error(start_response, "500 Internal Server Error", "internal_error", "internal error")
        return _error(start_response, "404 Not Found", "not_found", "unknown path")
    return app


def serve(library, host="127.0.0.1", port=8780):
    from wsgiref.simple_server import make_server
    with make_server(host, port, create_app(library)) as httpd:
        print(f"Neuronox Knowledge API on http://{host}:{port}{API_PREFIX}  (Ctrl+C to stop)")
        httpd.serve_forever()
