"""Opt-in Studio workspace from verified inputs. Never serve a folder or caller HTML."""
import re
from quantlab.gold_continuous_lab import html
from quantlab.gold_quarter_lab import checked, require

# Serve the complete reviewed release or fail before exposing a partial lab.
INPUTS = {
    "quarters.json": "31ff639a6808b2326b67b4cb4c83f1f5affed12e65fe98631d135ebcb7f6e252",
    "batch.json": "033f2c8b9762861c27c5aeaed3ed911495ea268ba36c3c87cdf577e56530021a",
    "readiness.json": "91ce2473cb3a600e782fb79e567fc8fb9117024ab7a9f15dbeacae9d652a0ee3",
    "expansion.json": "da005e5507229e6c828e69c9722401c15f4acf5bb7d4e6196c7e481ff94f0587",
    "cash-progress.json": "4333f529db6a4a02004fbad0885d257733818fb3be32182a57aac5796a94898c",
    "cash-progress-2.json": "f4886c6d43ca911fdea9621796b4381dcdcbe9eefc4e2ea045b15a6317bcca1b",
    "cash-progress-3.json": "be23a805d299ef53766294c4c14cae9c29349b3df2afbb2fa84dff830e951978",
    "trade-references-v2.json": "1e434b41385a96be5033915691c9bdc3be697addf7d4b55346df8f561cac8610",
    "price-audit.json": "2e530d7a3f8d73df4c19ccbc63f5da2233965a080b150ce16350dd5422ac7358",
    "etf-events.json": "83df21fc1c1d54bba24d216024fed9dd7c45f32abade695c278bf390020907ca",
}


def attach(assets,package,folder):
    for name, digest in INPUTS.items():
        checked(folder/name, digest)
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
