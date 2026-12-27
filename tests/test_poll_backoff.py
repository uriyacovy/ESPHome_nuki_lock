"""Exercise PollBackoff with a fake clock.

Run with: python3 -m unittest discover -s tests -v
Requires a C++ compiler; no ESPHome or connected lock is needed.
"""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

COMPONENT = Path(__file__).resolve().parents[1] / "components" / "nuki_lock"

HARNESS = r'''
#include <algorithm>
#include <cassert>
#include <cinttypes>
#define ESP_LOGD(...) ((void) 0)
static uint32_t now = 0;
uint32_t millis() { return now; }
@CONSTANTS@
struct NukiLockComponent {
@STRUCT@
};
@METHODS@
int main() {
  // The second start lets millis() wrap around between two attempts
  for (uint32_t start : {5000u, 4294960000u}) {
    NukiLockComponent::PollBackoff backoff;
    now = start;
    assert(backoff.elapsed());
    for (uint32_t expected : {1000u, 2000u, 4000u, 8000u, 16000u, 32000u, 60000u, 60000u, 60000u}) {
      backoff.on_result(false);
      now += expected - 1;
      assert(!backoff.elapsed());
      now += 1;
      assert(backoff.elapsed());
    }
    backoff.on_result(false);
    backoff.on_result(true);
    assert(backoff.elapsed());
  }
}
'''


class PollBackoffTest(unittest.TestCase):
    def test_delay_grows_and_resets(self):
        compiler = os.environ.get("CXX") or shutil.which("c++") or shutil.which("g++")
        if compiler is None:
            self.skipTest("no C++ compiler")
        header = (COMPONENT / "nuki_lock.h").read_text(encoding="utf-8")
        source = (COMPONENT / "nuki_lock.cpp").read_text(encoding="utf-8")
        code = (
            HARNESS.replace("@CONSTANTS@", "\n".join(re.findall(r"static const uint32_t POLL_RETRY\w+ = \d+;", header)))
            .replace("@STRUCT@", re.search(r"struct PollBackoff \{.*?\n        \};", header, re.S)[0])
            .replace("@METHODS@", "\n".join(re.findall(r"^\w+ NukiLockComponent::PollBackoff::.*?^\}", source, re.S | re.M)))
        )
        with tempfile.TemporaryDirectory() as tmp:
            cpp, binary = Path(tmp) / "test.cpp", Path(tmp) / "test"
            cpp.write_text(code, encoding="utf-8")
            subprocess.run([compiler, "-std=c++17", "-Wall", "-o", str(binary), str(cpp)], check=True)
            subprocess.run([str(binary)], check=True)


if __name__ == "__main__":
    unittest.main()
