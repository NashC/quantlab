"""Opt-in Studio workspace from verified inputs. Never serve a folder or caller HTML."""
import re
from quantlab.gold_continuous_lab import html
from quantlab.gold_quarter_lab import require


def attach(assets,package,folder):
    page = html(package,folder)
    scripts = re.findall(r"<script>(.*?)</script>",page,re.S)
    require(len(scripts) == 2)
    for i,script in enumerate(scripts):
        url = f"/gold-research-{i}.js"
        assets[url] = (script.encode(),"application/javascript")
        page = page.replace("<script>"+script+"</script>",f'<script src="{url}"></script>',1)
    link = '<a href="/gold-research#etf">Gold research</a>'
    for path,anchor in (("/",'<a href="/etf-lab">'),("/etf-lab",'<a href="/archive">')):
        body,mime=assets[path]
        require(anchor.encode() in body)
        assets[path]=(body.replace(anchor.encode(),(link+" · "+anchor).encode(),1),mime)
    page=page.replace("<header>",'<header><a href="/">Studio</a>',1)
    assets["/gold-research"]=(page.encode(),"text/html")
