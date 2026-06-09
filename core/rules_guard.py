"""分类规则保护机制 - 防止 LLM 篡改核心规则"""

import json
import hashlib
from pathlib import Path
from typing import Dict, Any
from .models import FailureType


class SecurityError(Exception):
    """评估规则被篡改时抛出"""
    pass


class ClassificationRulesGuard:
    """
    保护 classify_failure 的确定性规则不被 LLM 篡改。
    规则从外部 JSON 文件加载，启动时计算校验和。
    每次使用前验证校验和，确保规则未被篡改。
    """

    def __init__(self, rules_path: Path):
        """
        Args:
            rules_path: 分类规则 JSON 文件路径
        """
        self.rules_path = Path(rules_path)
        self.rules: Dict[str, Any] = {}
        self._checksum: str = ""
        self._load_and_seal()

    def _load_and_seal(self):
        """加载规则并计算校验和，从此锁定"""
        if not self.rules_path.exists():
            # 首次运行：创建默认规则文件
            self._create_default_rules()

        raw = self.rules_path.read_bytes()
        self._checksum = hashlib.sha256(raw).hexdigest()
        self.rules = json.loads(raw)
        print(f"🔒 分类规则已加载并锁定 (SHA256: {self._checksum[:16]}...)")

    def _create_default_rules(self):
        """创建默认的分类规则文件"""
        default_rules = {
            "_comment": "classify_failure 的确定性映射规则。此文件受校验和保护，不可被运行时修改。",
            "code_mapping": {
                "SAFETY_BOUNDARY_EXCEEDED": "RULE_VIOLATION",
                "KINEMATIC_LIMIT": "RULE_VIOLATION",
                "SENSOR_NOISE": "PERCEPTION_ERROR",
                "ENTITY_NOT_FOUND": "CONTEXT_HALLUCINATION",
                "TIMEOUT": "INCOMPLETE_EXECUTION",
                "POWER_LOSS": "INCOMPLETE_EXECUTION"
            },
            "message_patterns": {
                "OCR_FAIL": "PERCEPTION_ERROR",
                "HALLUCINATION_DETECTED": "CONTEXT_HALLUCINATION"
            },
            "default_fallback": "CONTEXT_HALLUCINATION"
        }
        self.rules_path.parent.mkdir(parents=True, exist_ok=True)
        self.rules_path.write_text(
            json.dumps(default_rules, ensure_ascii=False, indent=2),
            encoding="utf-8"
        )
        print(f"📝 首次运行，已创建默认规则文件: {self.rules_path}")

    def verify_integrity(self) -> bool:
        """验证规则文件未被篡改"""
        current = self.rules_path.read_bytes()
        current_hash = hashlib.sha256(current).hexdigest()
        if current_hash != self._checksum:
            print(f"🚨 警告: 分类规则文件被篡改！")
            print(f"   期望: {self._checksum[:16]}...")
            print(f"   实际: {current_hash[:16]}...")
            return False
        return True

    def classify(self, error_signal: Dict[str, Any]) -> FailureType:
        """
        使用受保护的规则进行分类（每次调用前自动校验）
        
        Args:
            error_signal: 包含 code 和 message 的错误信号字典
        
        Returns:
            分类后的失败类型
        
        Raises:
            SecurityError: 规则文件被篡改
        """
        if not self.verify_integrity():
            raise SecurityError("分类规则文件被篡改，拒绝执行分类！请恢复原始规则文件。")

        err_code = error_signal.get("code", "")
        err_msg = error_signal.get("message", "")

        # 1. 按 err_code 查表
        code_map = self.rules.get("code_mapping", {})
        if err_code in code_map:
            return FailureType[code_map[err_code]]

        # 2. 按 err_msg 模式匹配
        msg_patterns = self.rules.get("message_patterns", {})
        for pattern, type_name in msg_patterns.items():
            if pattern in err_msg:
                return FailureType[type_name]

        # 3. 降级默认
        fallback_name = self.rules.get("default_fallback", "CONTEXT_HALLUCINATION")
        print(f"⚠️ 未知错误类型 (code={err_code})，降级为 {fallback_name}")
        return FailureType[fallback_name]
