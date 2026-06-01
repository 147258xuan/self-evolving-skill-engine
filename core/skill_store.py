"""
技能存储层 — 管理技能文件夹的读写、索引、去重
"""
from __future__ import annotations
import os
import json
import shutil
from typing import List, Optional, Dict
from datetime import datetime
from .models import SkillManifest, SkillSignature, SkillStatus
import logging

logger = logging.getLogger(__name__)


class SkillStore:
    """技能仓库 — 文件系统存储 + 内存索引"""

    def __init__(self, base_path: str):
        self.base_path = base_path
        self._index: Dict[str, SkillManifest] = {}  # hash -> manifest
        self._name_index: Dict[str, List[str]] = {}  # name -> [hash, ...]
        os.makedirs(base_path, exist_ok=True)
        self._rebuild_index()

    def _rebuild_index(self):
        """扫描文件系统，重建索引"""
        self._index.clear()
        self._name_index.clear()
        for name in os.listdir(self.base_path):
            skill_dir = os.path.join(self.base_path, name)
            manifest_path = os.path.join(skill_dir, "manifest.json")
            if os.path.isdir(skill_dir) and os.path.exists(manifest_path):
                try:
                    with open(manifest_path, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                    manifest = SkillManifest(**data)
                    sig = SkillSignature(manifest.name, manifest.version, manifest.capabilities)
                    self._index[sig.hash] = manifest
                    self._name_index.setdefault(manifest.name, []).append(sig.hash)
                except Exception as e:
                    logger.warning(f"跳过损坏的技能 {name}: {e}")

    def save_skill(self, manifest: SkillManifest, code: str,
                   test_code: str = "") -> SkillSignature:
        """保存技能到文件系统并更新索引"""
        # 检查同名同版本是否存在且代码不同
        existing = self.get_skill(manifest.name, manifest.version)
        if existing:
            existing_code = self.load_skill_code(manifest.name)
            if existing_code and existing_code.strip() != code.strip():
                # 代码不同，自动递增版本
                try:
                    parts = manifest.version.split(".")
                    parts[-1] = str(int(parts[-1]) + 1)
                    manifest.version = ".".join(parts)
                    logger.info(f"检测到同名技能代码变更，自动升级到 v{manifest.version}")
                except (ValueError, IndexError):
                    manifest.version = manifest.version + ".1"

        sig = SkillSignature(manifest.name, manifest.version, manifest.capabilities)

        skill_dir = os.path.join(self.base_path, manifest.name)
        scripts_dir = os.path.join(skill_dir, "scripts")
        tests_dir = os.path.join(skill_dir, "tests")
        os.makedirs(scripts_dir, exist_ok=True)
        os.makedirs(tests_dir, exist_ok=True)

        # 写入清单
        with open(os.path.join(skill_dir, "manifest.json"), 'w', encoding='utf-8') as f:
            json.dump(manifest.__dict__, f, indent=2, ensure_ascii=False, default=str)

        # 写入主脚本
        with open(os.path.join(scripts_dir, "main.py"), 'w', encoding='utf-8') as f:
            f.write(code)

        # 写入测试
        if test_code:
            with open(os.path.join(tests_dir, "test_main.py"), 'w', encoding='utf-8') as f:
                f.write(test_code)

        # 更新索引
        self._index[sig.hash] = manifest
        self._name_index.setdefault(manifest.name, []).append(sig.hash)
        logger.info(f"技能已保存: {manifest.name}@{manifest.version} [{sig.hash}]")
        return sig

    def get_skill(self, name: str, version: str = None) -> Optional[SkillManifest]:
        """获取技能清单（默认最新版本）"""
        hashes = self._name_index.get(name, [])
        if not hashes:
            return None
        if version:
            for h in hashes:
                m = self._index[h]
                if m.version == version:
                    return m
            return None
        # 返回最新的
        return self._index[hashes[-1]]

    def load_skill_code(self, name: str) -> Optional[str]:
        """加载技能代码"""
        code_path = os.path.join(self.base_path, name, "scripts", "main.py")
        if os.path.exists(code_path):
            with open(code_path, 'r', encoding='utf-8') as f:
                return f.read()
        return None

    def find_by_capability(self, capability: str) -> List[SkillManifest]:
        """按能力标签搜索技能"""
        results = []
        for manifest in self._index.values():
            if capability in manifest.capabilities and manifest.status == SkillStatus.APPROVED:
                results.append(manifest)
        return results

    def list_skills(self, status: SkillStatus = None) -> List[SkillManifest]:
        """列出所有技能"""
        skills = list(self._index.values())
        if status:
            skills = [s for s in skills if s.status == status]
        return sorted(skills, key=lambda s: s.name)

    def deprecate_skill(self, name: str):
        """废弃技能"""
        for h in self._name_index.get(name, []):
            self._index[h].status = SkillStatus.DEPRECATED
        skill_dir = os.path.join(self.base_path, name)
        manifest_path = os.path.join(skill_dir, "manifest.json")
        if os.path.exists(manifest_path):
            with open(manifest_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            data['status'] = 'deprecated'
            with open(manifest_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2)

    def delete_skill(self, name: str):
        """彻底删除技能"""
        skill_dir = os.path.join(self.base_path, name)
        if os.path.exists(skill_dir):
            shutil.rmtree(skill_dir)
        for h in self._name_index.pop(name, []):
            self._index.pop(h, None)
