"""예전 이름. 같은 일을 하는 scripts/migrate_add_member_industry.py 를 쓴다(DB 협의 이름).
이 파일은 그쪽을 그대로 부른다(members.industry·job_role 만 더함)."""

import runpy
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.argv[0] = str(Path(__file__).with_name("migrate_add_member_industry.py"))
    runpy.run_path(sys.argv[0], run_name="__main__")
