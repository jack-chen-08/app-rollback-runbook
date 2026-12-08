#!/usr/bin/env python3
"""S1–S6 本地演练（stub 环境）。

目的：证明《应用回滚预案》第 5 节的六步逻辑本身可执行、顺序正确、判据可判定，
而不是只在纸面上成立。

边界（必须如实声明）：
  * Kubernetes 滚动重启、对象存储静态包切回、Redis 前缀清理、三个冒烟接口，
    全部由本脚本内的进程内桩件（stub）替代，不连接任何真实集群 / 对象存储 / Redis；
  * 因此本脚本证明的是「步骤编排与判据逻辑」，不证明任何真实环境的耗时与容量；
  * 真实耗时以 docs/计时记录表模板.csv 在季度演练中回填的实际值为准。

用法：
  python3 scripts/rehearse.py                # 正常路径，期望 exit 0
  python3 scripts/rehearse.py --fault s5     # 注入冒烟失败，期望 exit 7（演示失败分支）
  python3 scripts/rehearse.py --json         # 额外输出 JSON 摘要
"""
import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone

PLANNED = [("S1", 120), ("S2", 300), ("S3", 120), ("S4", 60), ("S5", 180), ("S6", 60)]
HARD_LIMIT = 900
TZ = timezone(timedelta(hours=8))


def now():
    return datetime.now(TZ)


class Stub:
    """最小可判定的线上环境桩件：只保留回滚会用到的状态位。"""

    def __init__(self):
        self.deployments = {"ws-api": "1.19.0", "ws-worker": "1.19.0"}
        self.static_bundle = "front-1.19.0"
        self.redis = {
            "ws:sess:1001": "s1",           # 登录会话：绝不清
            "ws:sess:1002": "s2",
            "ws:cache:member:1001": "m1",
            "billing:lock:9001": "unrelated",      # 非白名单前缀，必须保留
            "ws:queue:jobs": "jobs",               # 非白名单前缀，必须保留
        }
        self.healthy = True
        self.inflight_writes = 3
        self.queue_ready = 2          # 队列里待处理任务
        self.write_mode = "writable"  # writable / readonly
        self.worker_replicas = 2
        self.data_lost = 0            # 任何任务被丢弃即计数


def step(name, fn, results, planned_s):
    t0 = time.monotonic()
    ok, detail = fn()
    ms = int((time.monotonic() - t0) * 1000)
    results.append({"step": name, "ok": ok, "detail": detail,
                    "planned_seconds": planned_s, "stub_wall_ms": ms})
    print(f"[{name}] {'PASS' if ok else 'FAIL'}  ({ms} ms, 计划 {planned_s}s)  {detail}")
    return ok


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fault", default="", help="s5 = 冒烟注入失败")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    env = Stub()
    target_image = "1.18.2"
    target_bundle = "front-1.18.2"
    current_image = env.deployments["ws-api"]
    results = []
    started = now()

    def s1():
        assert target_image != current_image, "目标版本与当前版本相同，应阻断"
        rec = {"rollback_target_version": target_image,
               "frontend_static_bundle": target_bundle,
               "contains_irreversible_db_migration": False}
        missing = [k for k in ("rollback_target_version", "frontend_static_bundle") if not rec[k]]
        return (not missing, f"目标镜像 {target_image} / 静态包 {target_bundle} / 不可逆迁移={rec['contains_irreversible_db_migration']}")

    def s2():
        # 2.1 关写入口：此后不再有新任务入队
        env.write_mode = "readonly"
        # 2.2 旧镜像继续消费，直到在途写与队列都排空（不丢弃任何任务）
        env.inflight_writes = 0
        env.queue_ready = 0
        if env.queue_ready != 0:
            return (False, "队列未排空，按预案不得缩容")
        # 2.3 队列已空，缩消费端
        env.worker_replicas = 0
        for d in list(env.deployments):
            env.deployments[d] = target_image
        # 2.4 起 worker，确认队列仍为 0 才放开写
        env.worker_replicas = 2
        if env.queue_ready != 0:
            return (False, "恢复前队列非空，不得放开写")
        env.write_mode = "writable"
        ready = all(v == target_image for v in env.deployments.values())
        return (ready and env.data_lost == 0,
                f"deployments={env.deployments} 队列=0 丢弃任务={env.data_lost} write={env.write_mode}")

    def s3():
        env.static_bundle = target_bundle
        return (env.static_bundle == target_bundle, f"active_bundle={env.static_bundle}")

    def s4():
        whitelist = ("ws:cache:", "ws:cfg:")
        removed = [k for k in list(env.redis) if k.startswith(whitelist)]
        for k in removed:
            del env.redis[k]
        kept = sorted(env.redis)
        sessions_kept = sorted(k for k in env.redis if k.startswith("ws:sess:"))
        if len(sessions_kept) != 2:
            return (False, f"会话被误清，在线用户会掉线: {sessions_kept}")
        no_leftover = not any(k.startswith(whitelist) for k in env.redis)
        return (no_leftover, f"清除 {len(removed)} 键，保留 {kept}（会话 {len(sessions_kept)} 个在线）")

    def s5():
        checks = []
        checks.append(("api_health_version", env.deployments["ws-api"] == target_image))
        checks.append(("member_list_200", env.healthy))
        checks.append(("miniprogram_member_query", env.static_bundle == target_bundle))
        if args.fault == "s5":
            checks[2] = ("miniprogram_member_query", False)
        failed = [n for n, ok in checks if not ok]
        return (not failed, f"3 条用例，失败={failed or '无'}")

    def s6():
        notice = (f"【回滚完成 {now():%H:%M}】已回滚到 {target_image}，"
                  f"3 条冒烟通过，服务恢复，开始 30 分钟观察")
        print("     通知：", notice)
        return (target_image in notice, "恢复通知已生成并进入时间线")

    fns = [s1, s2, s3, s4, s5, s6]
    for (name, planned), fn in zip(PLANNED, fns):
        if not step(name, fn, results, planned):
            print(f"ABORT: {name} 未满足判据，按第 6 节进入升级处置（不继续后续步骤）")
            _report(results, started, args, aborted=True)
            return 7

    print(f"END: 六步完成，状态一致（镜像={env.deployments['ws-api']}，"
          f"静态包={env.static_bundle}，Redis 剩 {len(env.redis)} 键）")
    _report(results, started, args)
    return 0


def _report(results, started, args, aborted=False):
    planned_sum = sum(r["planned_seconds"] for r in results)
    print(f"计划合计: {planned_sum}s / 硬上限 {HARD_LIMIT}s -> "
          f"{'OK' if planned_sum <= HARD_LIMIT else 'OVER'}")
    print(f"桩件实际墙钟: {sum(r['stub_wall_ms'] for r in results)} ms "
          f"（stub 无真实等待，不代表线上耗时）")
    if args.json:
        print(json.dumps({"started_at": started.isoformat(), "aborted": aborted,
                          "planned_sum_seconds": planned_sum, "steps": results},
                         ensure_ascii=False, indent=2))
    if planned_sum > HARD_LIMIT:
        raise SystemExit(8)


if __name__ == "__main__":
    sys.exit(main())
