"""Benchmark 系统：评分、数据集、运行器"""

import csv
import json
from pathlib import Path
from typing import List, Dict, Optional, Callable, Tuple
from datetime import datetime
from .llm import call_llm


class BenchmarkScorer:
    """评分器：比较预测结果和标准答案"""

    @staticmethod
    def exact_match(predicted: str, expected: str) -> float:
        """精确匹配（忽略大小写和首尾空格）"""
        return 1.0 if predicted.strip().lower() == expected.strip().lower() else 0.0

    @staticmethod
    def contains_match(predicted: str, expected: str) -> float:
        """包含匹配（预测结果包含标准答案）"""
        return 1.0 if expected.strip().lower() in predicted.strip().lower() else 0.0

    @staticmethod
    def numeric_tolerance(predicted: str, expected: str, tolerance: float = 0.05) -> float:
        """数值容差匹配（±5%）"""
        try:
            pred_num = float(''.join(c for c in predicted if c.isdigit() or c in '.-'))
            exp_num = float(''.join(c for c in expected if c.isdigit() or c in '.-'))
            if exp_num == 0:
                return 1.0 if pred_num == 0 else 0.0
            return 1.0 if abs(pred_num - exp_num) / abs(exp_num) <= tolerance else 0.0
        except (ValueError, ZeroDivisionError):
            return 0.0

    @staticmethod
    def llm_judge(predicted: str, expected: str, rubric: str = "") -> float:
        """LLM-as-judge 评分"""
        if not rubric:
            rubric = "判断预测答案是否正确。只输出 1（正确）或 0（错误）。"
        prompt = f"标准答案: {expected}\n预测答案: {predicted}\n评分标准: {rubric}\n\n只输出 1 或 0:"
        try:
            resp = call_llm("你是一个严格的评分员。", prompt)
            return 1.0 if "1" in resp.strip() else 0.0
        except Exception:
            return BenchmarkScorer.exact_match(predicted, expected)


class BenchmarkDataset:
    """加载测试数据集（支持 JSON 和 CSV）"""

    def __init__(self, path: Path):
        """
        Args:
            path: 数据集文件路径
        """
        self.path = Path(path)
        self.cases: List[Dict[str, str]] = []
        self._load()

    def _load(self):
        if self.path.suffix == ".json":
            with open(self.path, "r", encoding="utf-8") as f:
                self.cases = json.load(f)
        elif self.path.suffix == ".csv":
            with open(self.path, "r", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                self.cases = list(reader)
        else:
            raise ValueError(f"不支持的格式: {self.path.suffix}")
        print(f"📂 加载 benchmark 数据集: {len(self.cases)} 条测试用例")

    def split(self, train_ratio: float = 0.7) -> Tuple[List[Dict[str, str]], List[Dict[str, str]]]:
        """拆分训练集和验证集"""
        split_idx = int(len(self.cases) * train_ratio)
        return self.cases[:split_idx], self.cases[split_idx:]


class BenchmarkRunner:
    """运行 benchmark 并跟踪进化历史"""

    def __init__(self, dataset: BenchmarkDataset, scorer_type: str = "exact"):
        """
        Args:
            dataset: 数据集
            scorer_type: 评分方式 (exact/contains/numeric/llm)
        """
        self.dataset = dataset
        self.scorer_type = scorer_type
        self.history: List[Dict] = []

    def run(
        self,
        predict_fn: Callable[[str], str],
        cases: Optional[List[Dict[str, str]]] = None,
    ) -> Dict:
        """
        运行一轮 benchmark
        
        Args:
            predict_fn: 预测函数，输入 question 字符串，输出预测答案
            cases: 可选，指定要运行的测试用例
        
        Returns:
            包含准确率、总数、通过数、失败案例的字典
        """
        if cases is None:
            cases = self.dataset.cases

        results = []
        for case in cases:
            question = case.get("question", case.get("input", ""))
            expected = case.get("answer", case.get("expected", case.get("ground_truth", "")))

            try:
                predicted = predict_fn(question)
            except Exception as e:
                results.append({
                    "question": question,
                    "expected": expected,
                    "predicted": "",
                    "score": 0.0,
                    "error": str(e)
                })
                continue

            score = self._score(str(predicted), str(expected))
            results.append({
                "question": question,
                "expected": expected,
                "predicted": str(predicted),
                "score": score
            })

        accuracy = sum(r["score"] for r in results) / len(results) if results else 0.0
        failed = [r for r in results if r["score"] < 1.0]

        iteration = len(self.history) + 1
        self.history.append({
            "iteration": iteration,
            "accuracy": accuracy,
            "total": len(results),
            "passed": len(results) - len(failed),
            "failed": len(failed),
            "timestamp": datetime.now().isoformat(),
        })

        return {
            "accuracy": accuracy,
            "total": len(results),
            "passed": len(results) - len(failed),
            "failed_cases": failed,
            "all_results": results
        }

    def _score(self, predicted: str, expected: str) -> float:
        scorers = {
            "exact": BenchmarkScorer.exact_match,
            "contains": BenchmarkScorer.contains_match,
            "numeric": BenchmarkScorer.numeric_tolerance,
            "llm": BenchmarkScorer.llm_judge,
        }
        return scorers.get(self.scorer_type, BenchmarkScorer.exact_match)(predicted, expected)

    def get_frontier(self) -> Dict:
        """获取历史最佳结果"""
        if not self.history:
            return {"accuracy": 0.0, "iteration": 0}
        return max(self.history, key=lambda x: x["accuracy"])

    def print_progress(self):
        """打印进度表"""
        if not self.history:
            return
        print(f"\n {'Iter':<6} {'Accuracy':<10} {'Delta':<8} {'Passed':<8} {'Frontier':<10} {'Status'}")
        print(" " + "-" * 55)
        frontier_acc = self.get_frontier()["accuracy"]
        for h in self.history:
            delta = h["accuracy"] - self.history[h["iteration"] - 2]["accuracy"] if h["iteration"] > 1 else 0
            is_frontier = h["accuracy"] >= frontier_acc
            status = "★ best" if is_frontier and h["iteration"] > 1 else ("baseline" if h["iteration"] == 1 else "")
            print(f" {h['iteration']:<6} {h['accuracy']:<10.1%} {delta:<+8.1%} {h['passed']}/{h['total']:<6} {frontier_acc:<10.1%} {status}")
