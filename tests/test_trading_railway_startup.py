"""Offline startup guard regression; never launches a real server."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

START=Path(__file__).resolve().parents[1]/"start.sh"

class RailwayStartupTests(unittest.TestCase):
    def test_railway_requires_volume(self):
        env={"PATH":os.environ["PATH"],"RAILWAY_ENVIRONMENT_ID":"fixture"}
        result=subprocess.run(["bash",str(START)],env=env,capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn("volume persistente",result.stderr)

    def test_railway_rejects_default_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            env={"PATH":os.environ["PATH"],"RAILWAY_ENVIRONMENT_ID":"fixture",
                 "RAILWAY_VOLUME_MOUNT_PATH":directory,"SECRET_KEY":"mude-esta-chave-antes-de-colocar-online",
                 "ADMIN_PASSWORD":"MudeEssaSenha123!"}
            result=subprocess.run(["bash",str(START)],env=env,capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0)
            self.assertIn("segredos exclusivos",result.stderr)
            self.assertFalse((Path(directory)/"storage").exists())

    def test_railway_uses_mounted_storage(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            bin_dir=root/"bin"
            bin_dir.mkdir()
            mock=bin_dir/"gunicorn"
            mock.write_text('#!/bin/sh\nprintf "%s\\n" "$DATABASE_PATH" "$STORAGE_DIR" "$EXPORT_DIR"\n')
            mock.chmod(0o755)
            env={"PATH":str(bin_dir)+":"+os.environ["PATH"],"RAILWAY_ENVIRONMENT_ID":"fixture",
                 "RAILWAY_VOLUME_MOUNT_PATH":directory,"SECRET_KEY":"s"*48,
                 "ADMIN_PASSWORD":"a"*24,"DATABASE_PATH":"/tmp/should-not-be-used.db"}
            result=subprocess.run(["bash",str(START)],env=env,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertIn(str(root/"storage"/"renda_digital_ia.db"),result.stdout)
            self.assertTrue((root/"storage"/"exports").is_dir())

if __name__=="__main__":
    unittest.main()
