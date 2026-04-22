import tempfile
import shutil
import os

class TempManager:
    def __init__(self, prefix="eypport_"):
        self.base_dir = tempfile.mkdtemp(prefix=prefix)

    def get_temp_dir(self) -> str:
        return self.base_dir

    def cleanup(self):
        try:
            if os.path.exists(self.base_dir):
                shutil.rmtree(self.base_dir)
        except Exception as e:
            print(f"Cleanup error: {e}")

    def create_package_dir(self, package_id: str) -> str:
        path = os.path.join(self.base_dir, package_id)
        if not os.path.exists(path):
            os.makedirs(path)
        return path
