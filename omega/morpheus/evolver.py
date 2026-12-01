"""Genetic Algorithm Architecture Evolver using DEAP + ORACLE SimPy Digital Twin."""

from __future__ import annotations

import random
from typing import Any

from deap import algorithms, base, creator, tools

from omega.core.events import EventBus
from omega.core.k8s_client import K8sClient
from omega.oracle.simulator import OracleSimulator

# Safe one-time DEAP creator registration
if not hasattr(creator, "OmegaFitnessMax"):
    creator.create("OmegaFitnessMax", base.Fitness, weights=(1.0,))
if not hasattr(creator, "OmegaIndividual"):
    creator.create("OmegaIndividual", list, fitness=creator.OmegaFitnessMax)


GENE_BOUNDS = [
    (1, 12),      # 0: worker_replicas
    (1, 6),       # 1: ledger_replicas
    (150, 1500),  # 2: cpu_limit_m
    (128, 1024),  # 3: mem_limit_mb
    (40, 85),     # 4: hpa_cpu_target
]


def _clamp_gene(idx: int, value: int) -> int:
    lo, hi = GENE_BOUNDS[idx]
    val = max(lo, min(hi, int(round(value))))
    if idx == 2:
        val = max(lo, min(hi, int(round(val / 50.0)) * 50))
    elif idx == 3:
        val = max(lo, min(hi, int(round(val / 64.0)) * 64))
    elif idx == 4:
        val = max(lo, min(hi, int(round(val / 5.0)) * 5))
    return val


def _chromosome_to_dict(ind: list[int]) -> dict[str, int]:
    return {
        "worker_replicas": int(ind[0]),
        "ledger_replicas": int(ind[1]),
        "cpu_limit_m": int(ind[2]),
        "mem_limit_mb": int(ind[3]),
        "hpa_cpu_target": int(ind[4]),
    }


def _compute_cost_index(spec: dict[str, int]) -> float:
    total_pods = spec["worker_replicas"] + spec["ledger_replicas"]
    cpu_cores = total_pods * (spec["cpu_limit_m"] / 1000.0)
    mem_gb = total_pods * (spec["mem_limit_mb"] / 1024.0)
    return round(cpu_cores * 10.0 + mem_gb * 4.0, 2)


class MorpheusEvolver:
    """Evolves Kubernetes deployment architectures with DEAP scored inside ORACLE's Digital Twin."""

    def __init__(
        self,
        k8s_client: K8sClient,
        oracle_simulator: OracleSimulator,
        event_bus: EventBus,
    ) -> None:
        self.k8s = k8s_client
        self.oracle = oracle_simulator
        self.event_bus = event_bus
        self.last_result: dict[str, Any] | None = None

    def _baseline_spec(self) -> dict[str, int]:
        state = self.k8s.get_cluster_state()
        compute = state["deployments"].get("compute-worker", {})
        ledger = state["deployments"].get("stateful-ledger", {})
        return {
            "worker_replicas": int(compute.get("replicas", 3)),
            "ledger_replicas": int(ledger.get("replicas", 2)),
            "cpu_limit_m": int(compute.get("cpu_limit_m", 500)),
            "mem_limit_mb": int(compute.get("mem_limit_mb", 256)),
            "hpa_cpu_target": int(compute.get("hpa_cpu_target", 70)),
        }

    def evolve(
        self,
        target_rps: int = 25000,
        generations: int = 8,
        pop_size: int = 16,
    ) -> dict[str, Any]:
        """Run a multi-generation DEAP genetic algorithm and return evolution history & winner."""
        target_rps = max(100, int(target_rps))
        generations = max(2, min(30, int(generations)))
        pop_size = max(6, min(48, int(pop_size)))

        rng = random.Random(42 + target_rps)

        # Evaluate current baseline first
        baseline_spec = self._baseline_spec()
        baseline_sim = self.oracle.evaluate_spec(
            target_rps=target_rps, spec=baseline_spec, sample_requests=90
        )
        baseline_cost = _compute_cost_index(baseline_spec)
        baseline = {
            **baseline_spec,
            "predicted_p95_ms": baseline_sim["predicted_p95_ms"],
            "predicted_availability_pct": baseline_sim["predicted_availability_pct"],
            "cost_index": baseline_cost,
        }

        eval_cache: dict[tuple[int, ...], tuple[float, float, float, float]] = {}

        def evaluate_individual(individual: list[int]) -> tuple[float]:
            key = tuple(int(x) for x in individual)
            if key in eval_cache:
                return (eval_cache[key][0],)

            spec = _chromosome_to_dict(individual)
            sim = self.oracle.evaluate_spec(
                target_rps=target_rps, spec=spec, sample_requests=60
            )
            p95 = float(sim["predicted_p95_ms"])
            avail = float(sim["predicted_availability_pct"])
            cost = _compute_cost_index(spec)

            latency_score = 1000.0 / (1.0 + p95 / 25.0)
            avail_score = avail * 2.5
            sla_penalty = 220.0 if p95 > 150.0 else 0.0
            cost_penalty = cost * 1.15
            fitness = max(1.0, round(latency_score + avail_score - sla_penalty - cost_penalty, 3))

            eval_cache[key] = (fitness, p95, avail, cost)
            return (fitness,)

        def random_individual() -> Any:
            genes = [
                rng.randint(1, 12),
                rng.randint(1, 6),
                rng.randrange(150, 1501, 50),
                rng.randrange(128, 1025, 64),
                rng.randrange(40, 86, 5),
            ]
            return creator.OmegaIndividual(genes)

        def mutate_individual(individual: list[int], indpb: float = 0.35) -> tuple[list[int]]:
            deltas = [2, 1, 200, 128, 10]
            for i in range(len(individual)):
                if rng.random() < indpb:
                    step = rng.randint(-deltas[i], deltas[i])
                    individual[i] = _clamp_gene(i, individual[i] + step)
            return (individual,)

        toolbox = base.Toolbox()
        toolbox.register("individual", random_individual)
        toolbox.register("population", tools.initRepeat, list, toolbox.individual)
        toolbox.register("evaluate", evaluate_individual)
        toolbox.register("mate", tools.cxTwoPoint)
        toolbox.register("mutate", mutate_individual, indpb=0.35)
        toolbox.register("select", tools.selTournament, tournsize=3)

        pop = toolbox.population(n=pop_size)
        # Seed population with current baseline so evolution always starts at or above baseline
        pop[0][:] = [
            baseline_spec["worker_replicas"],
            baseline_spec["ledger_replicas"],
            baseline_spec["cpu_limit_m"],
            baseline_spec["mem_limit_mb"],
            baseline_spec["hpa_cpu_target"],
        ]

        # Evaluate initial generation (Gen 0)
        for ind in pop:
            ind.fitness.values = toolbox.evaluate(ind)

        hof = tools.HallOfFame(1)
        hof.update(pop)

        generation_history: list[dict[str, Any]] = []

        def record_gen(gen_num: int, current_pop: list[Any]) -> None:
            fits = [ind.fitness.values[0] for ind in current_pop]
            best_ind = max(current_pop, key=lambda x: x.fitness.values[0])
            b_key = tuple(int(x) for x in best_ind)
            b_fit, b_p95, _, b_cost = eval_cache[b_key]
            generation_history.append(
                {
                    "generation": gen_num,
                    "best_fitness": round(float(b_fit), 2),
                    "avg_fitness": round(float(sum(fits) / len(fits)), 2),
                    "best_p95_ms": round(float(b_p95), 1),
                    "best_cost_index": round(float(b_cost), 2),
                    "best_chromosome": _chromosome_to_dict(best_ind),
                }
            )

        record_gen(0, pop)

        # Evolutionary loop using DEAP varAnd with elitism
        for gen in range(1, generations + 1):
            elite = toolbox.clone(hof[0])
            offspring = toolbox.select(pop, len(pop) - 1)
            offspring = algorithms.varAnd(offspring, toolbox, cxpb=0.6, mutpb=0.45)

            for ind in offspring:
                for i in range(len(ind)):
                    ind[i] = _clamp_gene(i, ind[i])
                if not ind.fitness.valid:
                    ind.fitness.values = toolbox.evaluate(ind)

            pop = [elite] + offspring
            hof.update(pop)
            record_gen(gen, pop)

        winner_ind = hof[0]
        winner_spec = _chromosome_to_dict(winner_ind)
        winner_sim = self.oracle.evaluate_spec(
            target_rps=target_rps, spec=winner_spec, sample_requests=90
        )
        winner_cost = _compute_cost_index(winner_spec)
        base_p95 = max(1.0, float(baseline["predicted_p95_ms"]))
        win_p95 = float(winner_sim["predicted_p95_ms"])
        improvement_pct = round(((base_p95 - win_p95) / base_p95) * 100.0, 1)

        winner = {
            **winner_spec,
            "predicted_p95_ms": win_p95,
            "predicted_availability_pct": winner_sim["predicted_availability_pct"],
            "cost_index": winner_cost,
            "latency_improvement_pct": improvement_pct,
        }

        result = {
            "target_rps": target_rps,
            "generations": generation_history,
            "baseline": baseline,
            "winner": winner,
        }
        self.last_result = result

        self.event_bus.emit(
            "MORPHEUS",
            "OK",
            (
                f"Evolution complete ({generations} gens x {pop_size} pop @ {target_rps:,} RPS): "
                f"p95 {baseline['predicted_p95_ms']}ms -> {winner['predicted_p95_ms']}ms "
                f"({improvement_pct:+.1f}%), winner={winner['worker_replicas']}w/{winner['ledger_replicas']}l @ {winner['cpu_limit_m']}m"
            ),
            meta={"winner": winner},
        )
        return result

    def deploy_chromosome(self, chromosome: dict[str, Any]) -> dict[str, Any]:
        """Deploy an evolved chromosome spec to compute-worker and stateful-ledger."""
        worker_replicas = _clamp_gene(0, int(chromosome.get("worker_replicas", 3)))
        ledger_replicas = _clamp_gene(1, int(chromosome.get("ledger_replicas", 2)))
        cpu_limit_m = _clamp_gene(2, int(chromosome.get("cpu_limit_m", 500)))
        mem_limit_mb = _clamp_gene(3, int(chromosome.get("mem_limit_mb", 256)))
        hpa_cpu_target = _clamp_gene(4, int(chromosome.get("hpa_cpu_target", 70)))

        worker_res = self.k8s.patch_deployment(
            name="compute-worker",
            replicas=worker_replicas,
            cpu_limit_m=cpu_limit_m,
            mem_limit_mb=mem_limit_mb,
            hpa_cpu_target=hpa_cpu_target,
        )
        ledger_res = self.k8s.patch_deployment(
            name="stateful-ledger",
            replicas=ledger_replicas,
            cpu_limit_m=cpu_limit_m,
            mem_limit_mb=mem_limit_mb,
            hpa_cpu_target=hpa_cpu_target,
        )

        deployed = {
            "ok": bool(worker_res.get("ok") and ledger_res.get("ok")),
            "spec": {
                "worker_replicas": worker_replicas,
                "ledger_replicas": ledger_replicas,
                "cpu_limit_m": cpu_limit_m,
                "mem_limit_mb": mem_limit_mb,
                "hpa_cpu_target": hpa_cpu_target,
            },
            "deployments": {
                "compute-worker": worker_res,
                "stateful-ledger": ledger_res,
            },
        }
        self.event_bus.emit(
            "MORPHEUS",
            "OK" if deployed["ok"] else "ERROR",
            (
                f"Deployed evolved architecture: compute-worker={worker_replicas}x, "
                f"stateful-ledger={ledger_replicas}x ({cpu_limit_m}m CPU, {mem_limit_mb}Mi RAM, HPA {hpa_cpu_target}%)"
            ),
            meta=deployed["spec"],
        )
        return deployed
