"""Localhost-only observer. HTTP GET has no control over jobs or the catalog."""
import json
import shutil
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile

from .catalog import Catalog, DEFAULT, ERRORS, entries, register, unregister
from .observe_sources import MAX_MEMBER, identity, snapshot
from .store import regular

WEB = Path(__file__).with_name("web")
STATIC = {"index.html":"text/html", "app.js":"text/javascript", "app.css":"text/css",
          "core.js":"text/javascript", "core.css":"text/css",
          "compare.js":"text/javascript", "compare.css":"text/css"}


def _json(data):
    return json.dumps(data,ensure_ascii=False,allow_nan=False).encode("utf8")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def headers_for(self, mime, length):
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Content-Security-Policy","default-src 'none'; "
                         "script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                         "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()

    def send(self, body, mime="application/json; charset=utf-8"):
        self.headers_for(mime,len(body))
        self.wfile.write(body)

    def asset(self,key):
        path, member, mime, stamp = self.server.catalog.lookup(key)
        if path.resolve()!=path or identity(regular(path))!=stamp:
            raise ValueError("resource changed")
        if member:
            with ZipFile(path) as z:
                if z.getinfo(member).file_size>MAX_MEMBER:
                    raise ValueError("oversize preview")
                self.send(z.read(member),mime)
        else:
            with path.open("rb") as f:
                self.headers_for(mime,stamp[0])
                shutil.copyfileobj(f,self.wfile,1024*256)

    def do_GET(self):
        addr=f"127.0.0.1:{self.server.server_port}"
        if (self.headers.get("Host")!=addr or self.headers.get("Origin", "http://"+addr)!="http://"+addr
                or self.headers.get("Sec-Fetch-Site","none") not in ("none","same-origin")):
            self.send_error(403)
            return
        catalog=self.server.catalog
        try:
            url=urlsplit(self.path)
            path=url.path
            if path=="/favicon.ico":
                self.send_response(204)
                self.end_headers()
            elif path=="/" or path[1:] in STATIC:
                name=path[1:] or "index.html"
                if name not in STATIC:
                    raise KeyError(name)
                self.send((WEB/name).read_bytes(), STATIC[name]+"; charset=utf-8")
            elif path=="/api/index":
                self.send(_json(catalog.refresh(force=url.query=="refresh=1")))
            elif path.startswith("/api/run/"):
                self.send(_json(catalog.detail(path[9:])))
            elif path.startswith("/asset/"):
                self.asset(path[7:])
            else:
                self.send_error(404)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            return
        except ERRORS:
            self.send_error(404, "Resource unavailable")


def server(catalog, port=0):
    if not 0<=port<=65535:
        raise ValueError("端口应为 0–65535")
    catalog.refresh()
    httpd=ThreadingHTTPServer(("127.0.0.1",port),Handler)
    httpd.catalog=catalog
    return httpd


def add_arguments(sub, absolute):
    for name,desc in (("register","登记已有工作区或可移植的展示包"),
                      ("catalog","列出本机已登记的记录"),
                      ("unregister","从本机目录取消登记，不删除实验"),
                      ("observe","在浏览器打开本机观察室"),
                      ("snapshot","发布一份过程图或高斯快照，不改变正式交稿")):
        p=sub.add_parser(name,help=desc)
        if name!="snapshot":
            p.add_argument("--catalog",type=absolute,default=DEFAULT,help="本机路径索引文件")
        if name in ("observe","register"):
            p.add_argument("paths",nargs="*" if name=="observe" else "+",type=absolute)
        if name=="unregister":
            p.add_argument("ids",nargs="+",help="catalog 命令显示的编号")
        if name=="observe":
            p.add_argument("--watch",action="append",default=[],type=absolute,
                           help="检查这一目录的直接子目录，可重复指定")
            p.add_argument("--only",action="store_true",help="只看给定路径，不读长期索引")
            p.add_argument("--no-open",action="store_true",help="只打印本机地址")
            p.add_argument("--port",type=int,default=0,help="端口，默认自动选择")
        if name=="snapshot":
            p.add_argument("workspace",type=absolute)
            p.add_argument("arm")
            p.add_argument("asset",type=absolute)
            p.add_argument("--label",required=True)
            p.add_argument("--note",default="")
            p.add_argument("--tool",action="append",default=[])


def cli(args):
    if args.cmd=="snapshot":
        return snapshot(args.workspace,args.arm,args.asset,args.label,args.note,args.tool)
    if args.cmd=="register":
        return register(args.catalog,args.paths)
    if args.cmd=="unregister":
        return unregister(args.catalog,args.ids)
    if args.cmd=="catalog":
        items=entries(args.catalog)
        for k,path in items.items():
            print(k, path)
        if not items:
            print("本机索引为空。用 register 登记，或用 observe 后接目录临时查看。")
        return
    c=Catalog(None if args.only else args.catalog,args.paths,args.watch)
    with server(c,args.port) as httpd:
        url=f"http://127.0.0.1:{httpd.server_port}/"
        print(f"观察室 {url}  仅本机可见。按 Ctrl+C 关闭。",flush=True)
        if not args.no_open:
            timer=threading.Timer(.15,webbrowser.open,args=(url,))
            timer.daemon=True
            timer.start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
