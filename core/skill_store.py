"""技能存储与持久化"""

import json
from pathlib import Path
from typing import Dict, List, Optional
from .models import Skill, ErrorAppendixEntry, FixAttempt, SkillSnapshot


class SkillStore:
    """技能文件系统存储管理"""

    def __init__(self, data_dir: Optional[Path] = None):
        """
        Args:
            data_dir: 数据存储目录，默认当前目录下的 data/
        """
        self.data_dir = Path(data_dir) if data_dir else Path("./data")
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _skill_path(self, skill_id: str) -> Path:
        return self.data_dir / f"skill_{skill_id}.json"

    def _appendix_path(self) -> Path:
        return self.data_dir / "appendix_store.json"

    def _fix_history_path(self) -> Path:
        return self.data_dir / "fix_history.json"

    def _snapshots_path(self, skill_id: str) -> Path:
        return self.data_dir / f"snapshots_{skill_id}.json"

    # ========== 技能操作 ==========

    def save_skill(self, skill: Skill) -> None:
        """保存技能到文件"""
        path = self._skill_path(skill.skill_id)
        path.write_text(json.dumps(skill.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"💾 技能已持久化: {path.name}")

    def load_skill(self, skill_id: str) -> Optional[Skill]:
        """从文件加载技能"""
        path = self._skill_path(skill_id)
        if not path.exists():
            return None
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            return Skill.from_dict(d)
        except Exception as e:
            print(f"⚠️ 加载技能 {skill_id} 失败: {e}")
            return None

    def list_skills(self) -> List[Skill]:
        """列出所有技能"""
        skills = []
        for f in self.data_dir.glob("skill_*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                skills.append(Skill.from_dict(d))
            except Exception as e:
                print(f"⚠️ 加载 {f.name} 失败: {e}")
        return skills

    def delete_skill(self, skill_id: str) -> bool:
        """删除技能（包括快照）"""
        path = self._skill_path(skill_id)
        snapshots_path = self._snapshots_path(skill_id)
        
        deleted = False
        if path.exists():
            path.unlink()
            deleted = True
        if snapshots_path.exists():
            snapshots_path.unlink()
        
        return deleted

    # ========== 附录操作 ==========

    def save_appendix(self, entries: List[ErrorAppendixEntry]) -> None:
        """保存错误附录"""
        path = self._appendix_path()
        data = [e.to_dict() for e in entries]
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_appendix(self) -> List[ErrorAppendixEntry]:
        """加载错误附录"""
        path = self._appendix_path()
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return [ErrorAppendixEntry.from_dict(d) for d in data]
        except Exception as e:
            print(f"⚠️ 加载附录失败: {e}")
            return []

    # ========== 修复历史操作 ==========

    def save_fix_history(self, attempts: List[FixAttempt]) -> None:
        """保存修复尝试历史"""
        path = self._fix_history_path()
        data = [a.to_dict() for a in attempts]
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_fix_history(self) -> List[FixAttempt]:
        """加载修复尝试历史"""
        path = self._fix_history_path()
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return [FixAttempt.from_dict(d) for d in data]
        except Exception as e:
            print(f"⚠️ 加载修复历史失败: {e}")
            return []

    # ========== 快照操作 ==========

    def save_snapshots(self, skill_id: str, snapshots: List[SkillSnapshot]) -> None:
        """保存技能快照"""
        path = self._snapshots_path(skill_id)
        data = [
            {
                "snapshot_id": s.snapshot_id,
                "skill_id": s.skill_id,
                "skill_state": s.skill_state,
                "error_count_at_snapshot": s.error_count_at_snapshot,
                "created_at": s.created_at,
            }
            for s in snapshots
        ]
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_snapshots(self, skill_id: str) -> List[SkillSnapshot]:
        """加载技能快照"""
        path = self._snapshots_path(skill_id)
        if not path.exists():
            return []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return [
                SkillSnapshot(
                    snapshot_id=s["snapshot_id"],
                    skill_id=s["skill_id"],
                    skill_state=s["skill_state"],
                    error_count_at_snapshot=s["error_count_at_snapshot"],
                    created_at=s["created_at"],
                )
                for s in data
            ]
        except Exception as e:
            print(f"⚠️ 加载快照失败: {e}")
            return []
