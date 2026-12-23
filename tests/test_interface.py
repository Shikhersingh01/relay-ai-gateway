"""HTTP handler tests use a memory socket. The JavaScript test needs an existing Node executable."""
from html.parser import HTMLParser
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
from types import SimpleNamespace
import unittest

from relay.gateway import Gateway
from relay.server import Handler
from relay.tasks import ROOT, PROBES, tasks, outputs
from tests.test_gateway import Fixture, fixture_profile


class Socket:
    def __init__(self, request):
        self.input=io.BytesIO(request)
        self.output=io.BytesIO()

    def makefile(self,*args,**kwargs):
        return self.input

    def sendall(self,data):
        self.output.write(data)


def http(gateway,path,body=None,origin=None,host="127.0.0.1:8766",mime="application/json"):
    method="GET" if body is None else "POST"
    payload=body if isinstance(body,bytes) else json.dumps(body).encode()
    message=(f"{method} {path} HTTP/1.1\r\nHost: {host}\r\nContent-Type: {mime}\r\n"
             f"Content-Length: {len(payload)}\r\nConnection: close\r\n")
    if origin:
        message+=f"Origin: {origin}\r\n"
    wire=Socket((message+"\r\n").encode()+payload)
    Handler(wire,("127.0.0.1",5500),SimpleNamespace(server_port=8766,gateway=gateway,message="fixture"))
    headers,data=wire.output.getvalue().split(b"\r\n\r\n",1)
    return int(headers.split()[1]),data


class Parse(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=[]
        self.assets=[]

    def handle_starttag(self,tag,attrs):
        fields=dict(attrs)
        if "id" in fields:
            self.ids.append(fields["id"])
        if "src" in fields:
            self.assets.append(fields["src"])


class Interface(unittest.TestCase):
    def setUp(self):
        model=Fixture()
        self.gateway=Gateway(model,fixture_profile(model))

    def test_browser_contract(self):
        for route in ("/","/campus.html","/api/status","/api/traces"):
            self.assertEqual(http(self.gateway,route)[0],200)
        self.assertIn(b'data-server="on"',http(self.gateway,"/")[1])
        body={"prompt":"short question","kind":"reasoning"}
        code,result=http(self.gateway,"/api/route",body)
        self.assertEqual(code,200)
        self.assertTrue(json.loads(result)["fallback"])
        self.assertEqual(json.loads(http(self.gateway,"/api/route",body)[1])["cache"],"hit")
        self.assertEqual(http(self.gateway,"/api/clear",{})[0],200)
        self.assertNotIn(b"short question",http(self.gateway,"/api/traces")[1])

    def test_no_models(self):
        self.assertFalse(json.loads(http(None,"/api/status")[1])["ready"])
        self.assertEqual(http(None,"/api/route",{})[0],503)
        self.assertEqual(http(None,"/")[0],200)

    def test_wrong_origin_and_input(self):
        self.assertEqual(http(self.gateway,"/api/traces",host="elsewhere")[0],403)
        self.assertEqual(http(self.gateway,"/api/route",{},origin="https://example.org")[0],403)
        self.assertEqual(http(self.gateway,"/api/route",{},mime="text/plain")[0],415)
        self.assertEqual(http(self.gateway,"/api/route",b"xx")[0],400)
        self.assertEqual(http(self.gateway,"/api/route",b"x"*13000)[0],413)
        self.assertEqual(http(self.gateway,"/api/route",{"prompt":"x","kind":"qa","endpoint":"override"})[0],400)
        self.assertEqual(http(self.gateway,"/../data/heldout.json")[0],404)

    def test_page_integrity(self):
        page=(ROOT/"docs/index.html").read_text(encoding="utf-8")
        parser=Parse()
        parser.feed(page)
        self.assertFalse(parser.assets)
        self.assertEqual(len(parser.ids),len(set(parser.ids)))
        self.assertTrue(set(re.findall(r'\$\("([a-zA-Z]+)"\)',page)).issubset(set(parser.ids)))
        self.assertIn('data-server="off"',page)
        self.assertIn('href="campus.html"',page)
        self.assertNotIn("/*CONTENT*/",page)
        self.assertEqual(page.count("<script>"),1)
        self.assertEqual(page.count("</script>"),1)

    @unittest.skipUnless(shutil.which("node"),"Optional JS parity check needs Node")
    def test_js_scoring(self):
        script=(ROOT/"docs/index.html").read_text(encoding="utf-8").split("<script>")[1].split("</script>")[0]
        subprocess.run(["node","--check"],input=script.encode(),check=True)
        batch=[]
        for split in ("calibration","heldout"):
            for t in tasks(split):
                batch.append(dict(kind=t.kind,answers=t.answers,id=t.id,
                                  expected=outputs(t.answers[0]) if t.kind=="coding" else None))
        code=script.split("const $=id=>")[0]
        code+="\nconst batch="+json.dumps(batch)+";\n"+r"""
        if(DATA.practice.length!==36)throw Error("practice count");
        for(const t of batch){
          if(!t.answers.every(a=>gradeLocal(t,a,DATA.probes)[0]))throw Error(t.id);
          if(gradeLocal(t,t.kind==="coding"?"0":"-11111",DATA.probes)[0])throw Error(t.id);
        }
        const codeCase=batch.find(t=>t.id==='h-coding-08');
        if(!gradeLocal(codeCase,"sum(sorted(xs)[:-1])",DATA.probes)[0])throw Error("equivalence");
        if(gradeLocal(codeCase,"xs.push(0)",DATA.probes)[0])throw Error("unsafe operation");
        """
        subprocess.run(["node"],input=code.encode(),check=True)
