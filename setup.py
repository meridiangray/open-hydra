"""setup.py — build-time only: download the flag SVGs (src/hydra/wiki/look/flagdata.py) and the map's browser
libraries (src/hydra/wiki/look/mapvendor.py), pinned npm packages, and the register's country outlines
(src/hydra/geo/registerdata.py, Natural Earth) into the wheel, so an installed hydra has them while the repo
stores none of them."""
import importlib.util
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

_spec = importlib.util.spec_from_file_location("flagdata", Path(__file__).parent / "src/hydra/wiki/look/flagdata.py")
flagdata = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(flagdata)
_spec = importlib.util.spec_from_file_location("mapvendor", Path(__file__).parent / "src/hydra/wiki/look/mapvendor.py")
mapvendor = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mapvendor)
_spec = importlib.util.spec_from_file_location("registerdata", Path(__file__).parent / "src/hydra/geo/registerdata.py")
registerdata = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(registerdata)


class build_py(build_py):
    def run(self):
        super().run()
        flagdata.fetch(Path(self.build_lib) / "hydra/wiki/assets/flags")
        mapvendor.fetch(Path(self.build_lib) / "hydra/wiki/assets/vendor")
        registerdata.fetch("adm0", Path(self.build_lib) / "hydra/geo")


setup(cmdclass={"build_py": build_py})
