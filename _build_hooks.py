"""Hatchling build hook: embed the current git commit into the wheel."""

import os
import subprocess

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CommitHook(BuildHookInterface):
    def initialize(self, version, build_data):
        try:
            commit = subprocess.check_output(
                ['git', 'rev-parse', '--short', 'HEAD'],
                cwd=self.root, text=True).strip()
        except (subprocess.CalledProcessError, OSError):
            commit = 'unknown'
        with open(os.path.join(self.root, '_commit.py'), 'w') as fp:
            fp.write('COMMIT = {!r}\n'.format(commit))
