"""Rebuild a private US quality package from the frozen local inputs."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from quantlab import quality_snapshot as snapshot
from quantlab.explore_variants import _folder
from quantlab.historian import require
from quantlab.universe_attribution import RECEIPTS

MATRICES = (
    "7911c95267388116c89d3b83d13a06cdd5439e6e8d1b3444f8ed40570dcc8a7c",
    "f7c128eda70d4326880cddca9615d850c87a272c63e5b5ecacdebe9029d7984e",
    "6fa94674184de2fb23040cc12df8c5dae89defd5a8bf65a844a32386c57e5a30",
    "fd196fa4d895076883f19b8016282344845639ab01d234d11ec5b055bc8d49da",
)


def run(name,*args,output=None):
    print(name,file=sys.stderr,flush=True)
    cmd = [sys.executable,"-B","-m","quantlab."+name,*args]
    if output is None:
        subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL)
    else:
        with output.open("xb") as stream:
            subprocess.run(cmd,check=True,stdout=stream)
        json.loads(output.read_bytes())


def rebuild(root):
    require(root.resolve()==root.absolute() and not {"Dropbox","CloudStorage","Mobile Documents","OneDrive",
            ".git"}.intersection(root.parts),"Use a private local root")
    with TemporaryDirectory(prefix="quality-release-") as temp:
        folder = Path(temp).resolve()
        catalog = _folder(folder/"catalog",create=True)
        source = _folder(folder/"source",create=True)
        work = _folder(folder/"work",create=True)
        run("quality_snapshot","inventory",work)
        run("archive_catalog","--folder",catalog,"build")
        (catalog_file,) = catalog.glob("*.sqlite")
        key = catalog_file.stem
        run("mandate_history","--folder",catalog,"build",key)
        (history,) = catalog.glob("*.mandates.sqlite")
        audit = source/"survivorship-audit.json"
        run("survivorship","--folder",catalog,key,*MATRICES,output=audit)
        run("rolling_universe",RECEIPTS[2021],catalog,history.name.split(".")[0],audit,
            source/"eligibility-2021-25.sqlite",output=source/"eligibility-2021-25.json")
        run("universe_attribution",catalog,audit,source/"attribution.sqlite",output=source/"attribution.json")
        run("concentration_study",catalog,source/"attribution.json",source/"exposure-study.sqlite",
            output=source/"exposure-study.json")
        run("security_registry",catalog,source,source/"registry.sqlite")
        run("source_crosscheck",output=source/"source-check.json")
        run("lifecycle_qualification",source,source/"lifecycle.sqlite")
        run("concentration_study",catalog,source/"attribution.json",work/"replay.sqlite",output=work/"replay.json")
        run("quality_release",source,work)
        release = snapshot.package(source,catalog,work,root)
        snapshot.verify(root/release,release)
        return release


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination",type=Path,default=snapshot.STORE)
    args = parser.parse_args()
    os.umask(0o077)
    print(rebuild(args.destination))
