"""The configurator's reasoning over an SPL's feature model.

The model is read with flamapy and solved with a SAT solver (pysat), the way
FeatureIDE and Kconfig configure: every answer is a consequence of the whole
model, never of a rule kept by hand.

What the solver is given is what ``splent product:validate`` checks, so a
selection the configurator accepts is one the CLI accepts:

- the model's own rules (tree, groups, cross-tree constraints);
- a node without a package is selected only as the parent of a selected
  node, as the CLI infers abstract parents and nothing else;
- a parameter node is selected exactly when the feature declaring its
  parameter is in the product and the parameter's default selects it, since
  a product built from the configurator's commands keeps the defaults;
- a feature is in a product only with the features its contract requires,
  and never when one of them is not in the model.

A configuration is the set of features with a package. The rest follows.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import tempfile
import threading
from dataclasses import dataclass, field

FEATURE_PREFIX = "splent_feature_"

logger = logging.getLogger(__name__)

_CACHE: dict[str, "Engine"] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_SIZE = 16


class ModelError(ValueError):
    """The model cannot be read or has no configuration at all."""


@dataclass
class Node:
    name: str
    parent: str | None
    package: str = ""
    attributes: dict = field(default_factory=dict)
    children: list = field(default_factory=list)
    # (kind, [member names]) for each relation under this node
    groups: list = field(default_factory=list)

    @property
    def short(self) -> str:
        return self.package.removeprefix(FEATURE_PREFIX) if self.package else ""


def engine_for(uvl: str, parameters=None, requires=None) -> "Engine":
    """The engine for a model, built once per model, parameters and contract
    requirements (flamapy takes about a second on a hundred features)."""
    key = hashlib.sha256(
        json.dumps(
            [uvl, parameters or [], requires or {}], sort_keys=True, default=str
        ).encode()
    ).hexdigest()
    with _CACHE_LOCK:
        engine = _CACHE.get(key)
    if engine is None:
        engine = Engine(uvl, parameters, requires)
        with _CACHE_LOCK:
            if len(_CACHE) >= _CACHE_SIZE:
                _CACHE.pop(next(iter(_CACHE)))
            _CACHE[key] = engine
    return engine


def _satisfiable(solver_class, clauses) -> bool:
    with solver_class(name="glucose3", bootstrap_with=clauses) as solver:
        return solver.solve()


def _read_model(uvl: str):
    from flamapy.metamodels.fm_metamodel.transformations import UVLReader
    from flamapy.metamodels.pysat_metamodel.transformations.fm_to_pysat import (
        FmToPysat,
    )

    handle = tempfile.NamedTemporaryFile(
        "w", suffix=".uvl", delete=False, encoding="utf-8"
    )
    try:
        handle.write(uvl)
        handle.close()
        logging.disable(logging.CRITICAL)
        try:
            fm = UVLReader(handle.name).transform()
            transformation = FmToPysat(fm)
            transformation.transform()
        finally:
            logging.disable(logging.NOTSET)
    except Exception as e:  # noqa: BLE001 - flamapy raises many kinds
        raise ModelError(f"the model cannot be read: {e}") from e
    finally:
        try:
            os.unlink(handle.name)
        except OSError:
            pass
    return fm, transformation.destination_model


def _kind(relation) -> str:
    for kind in ("mandatory", "optional", "alternative", "or"):
        check = getattr(relation, f"is_{kind}", None)
        if callable(check) and check():
            return kind
    return "cardinality"


class Engine:
    """One SPL model, solved.

    ``parameters`` is the index's list of parameter nodes with their default
    (splent_cli uvl_params.defaults) and ``requires`` maps a feature's short
    name to the short names its contract requires.
    """

    def __init__(self, uvl: str, parameters=None, requires=None):
        from pysat.solvers import Solver

        fm, sat = _read_model(uvl)
        self.nodes: dict[str, Node] = {}
        self.order: list[str] = []
        self._walk(fm.root, None)
        self.root = fm.root.name
        self.var: dict[str, int] = dict(sat.variables)
        self.packaged = [n for n in self.order if self.nodes[n].package]
        self.by_short = {self.nodes[n].short: n for n in self.packaged}
        self.parameters = {
            p["node"]: p
            for p in parameters or []
            if isinstance(p, dict) and p.get("node") in self.var
        }
        # Why a feature can never be in a product, beyond the model.
        self.forbidden: dict[str, str] = {}
        self.requires: dict[str, list[str]] = {}

        clauses = [list(c) for c in sat.get_all_clauses()]
        clauses.append([self.var[self.root]])
        # Leaves with no package that the index does not describe.
        undescribed: list[str] = []
        for name in self.order:
            node = self.nodes[name]
            if node.package or name == self.root:
                continue
            v = self.var[name]
            if name in self.parameters:
                param = self.parameters[name]
                owner = param.get("feature") or ""
                if param.get("default") and owner in self.var:
                    clauses.append([-self.var[owner], v])
                    clauses.append([-v, self.var[owner]])
                else:
                    clauses.append([-v])
            elif node.children:
                clauses.append([-v] + [self.var[c] for c in node.children])
            else:
                # A parameter node no index entry describes, or an abstract
                # leaf: the CLI never selects either.
                undescribed.append(name)
        for short, needed in (requires or {}).items():
            name = self.by_short.get(short)
            if not name:
                continue
            for dep in needed or []:
                target = self.by_short.get(dep)
                if target is None:
                    self.forbidden[name] = dep
                    clauses.append([-self.var[name]])
                elif target != name:
                    self.requires.setdefault(name, []).append(target)
                    clauses.append([-self.var[name], self.var[target]])
        # Nodes left free because the index did not say how to set them.
        self.relaxed: list[str] = []
        strict = clauses + [[-self.var[n]] for n in undescribed]
        if _satisfiable(Solver, strict):
            clauses = strict
        elif undescribed and _satisfiable(Solver, clauses):
            # An index built without the solver lists no parameters, and a
            # mandatory parameter forced off leaves no product at all. Those
            # nodes are left to the model instead, so the line still
            # configures.
            self.relaxed = undescribed
            logger.warning(
                "%s has no valid configuration with %s off; the index does "
                "not describe them, so they are left to the model",
                self.root,
                ", ".join(undescribed),
            )
        else:
            raise ModelError("the model has no valid configuration")
        self._clauses = clauses
        self._solver_class = Solver
        self._lock = threading.Lock()
        self._solver = Solver(name="glucose3", bootstrap_with=clauses)

    def _walk(self, feature, parent) -> None:
        stack = [(feature, parent)]
        while stack:
            current, parent_name = stack.pop()
            attributes = {
                attr.name: str(attr.default_value).strip("'\"")
                for attr in (current.get_attributes() or [])
            }
            node = Node(
                name=current.name,
                parent=parent_name,
                package=attributes.get("package", ""),
                attributes=attributes,
            )
            self.nodes[current.name] = node
            self.order.append(current.name)
            pending = []
            for relation in current.get_relations():
                members = [child.name for child in relation.children]
                node.children.extend(members)
                node.groups.append((_kind(relation), members))
                pending.extend(relation.children)
            stack.extend((child, current.name) for child in reversed(pending))

    # -- solving -------------------------------------------------------

    def _solve(self, assumptions) -> bool:
        return self._solver.solve(assumptions=assumptions)

    def _model(self) -> set[int]:
        return {lit for lit in self._solver.get_model() if lit > 0}

    def _core(self, assumptions) -> list[int]:
        return list(self._solver.get_core() or [])

    def _names(self, literals, decided) -> list[str]:
        by_var = {self.var[n]: n for n in decided}
        names = {by_var[abs(lit)] for lit in literals if abs(lit) in by_var}
        return [n for n in self.order if n in names]

    def evaluate(self, selected) -> dict:
        """Everything the page shows for one set of decisions.

        ``selected`` are the features the person ticked. The result says
        which names the model does not know, whether the decisions conflict
        (and which of them), the features they force in and out with the
        reason, the product (decisions plus forced) and whether it is
        complete, and when not, the groups still waiting for a choice.
        """
        with self._lock:
            return self._evaluate(selected)

    def _evaluate(self, selected) -> dict:
        unknown = [s for s in selected or [] if s not in self.var]
        decided = [n for n in self.order if n in set(selected or [])]
        decided = [n for n in decided if self.nodes[n].package]
        assumptions = [self.var[n] for n in decided]
        result = {
            "unknown": unknown,
            "conflict": [],
            "forced_on": {},
            "forced_off": {},
            "product": [],
            "complete": False,
            "pending": [],
            "parameters_on": [],
            "groups_needed": [],
            "suggestion": [],
        }
        if not self._solve(assumptions):
            core = self._core(assumptions)
            result["conflict"] = self._names(core, decided) or decided
            return result

        on, off, active = self._backbone(assumptions, decided)
        result["groups_needed"] = self._groups_needed(set(decided) | active)
        for name in on:
            result["forced_on"][name] = self._reason_on(name, assumptions, decided)
        for name in off:
            reason = self._reason_off(name, assumptions, decided)
            if reason is not None:
                result["forced_off"][name] = reason

        chosen = set(decided) | set(on)
        product = [n for n in self.packaged if n in chosen]
        result["product"] = product
        full = [self.var[n] if n in chosen else -self.var[n] for n in self.packaged]
        if self._solve(full):
            result["complete"] = True
            model = self._model()
            result["parameters_on"] = [
                {"node": n, "says": self.parameters[n].get("says", "")}
                for n in self.order
                if n in self.parameters and self.var[n] in model
            ]
        else:
            result["pending"] = self._pending(chosen, off, active)
            result["suggestion"] = [
                n for n in self._smallest(decided) if n not in chosen
            ]
        return result

    def _backbone(self, assumptions, decided) -> tuple[list, list, set]:
        """The features every configuration with these decisions has, and
        the ones none has, among those not decided, plus every node (with a
        package or not) all of them have. Each candidate is tested once;
        every model found clears the candidates it disagrees with."""
        self._solve(assumptions)
        model = self._model()
        candidates = {n: self.var[n] in model for n in self.order if n not in decided}
        on, off = [], []
        for name in self.order:
            if name not in candidates:
                continue
            value = candidates.pop(name)
            v = self.var[name]
            if self._solve(assumptions + [-v if value else v]):
                found = self._model()
                for other in list(candidates):
                    if (self.var[other] in found) != candidates[other]:
                        candidates.pop(other)
            else:
                (on if value else off).append(name)
        packaged = set(self.packaged)
        return (
            [n for n in on if n in packaged],
            [n for n in off if n in packaged],
            set(on),
        )

    def _groups_needed(self, active) -> list[str]:
        """The nodes whose alternative or or group must take a member, since
        every configuration with these decisions has the node."""
        return [
            name
            for name in self.order
            if name in active
            and any(
                kind in ("alternative", "or") for kind, _ in self.nodes[name].groups
            )
        ]

    def _reason_on(self, name, assumptions, decided) -> dict:
        self._solve(assumptions + [-self.var[name]])
        by = self._names(self._core(assumptions), decided)
        return {"by": by, "core": not by}

    def _reason_off(self, name, assumptions, decided) -> dict | None:
        """Why ``name`` cannot be added, or None when it can be, by switching
        the choice of an alternative group it belongs to."""
        if name in self.forbidden:
            return {"by": [], "missing": self.forbidden[name], "dead": False}
        siblings = self._alternative_siblings(name)
        kept = [n for n in decided if n not in siblings]
        rest = [self.var[n] for n in kept] + [self.var[name]]
        if siblings and self._solve(rest):
            return None
        if not self._solve(rest):
            by = self._names(self._core(rest), kept)
        else:  # pragma: no cover - the backbone said otherwise
            by = []
        return {"by": by, "missing": "", "dead": not by}

    def _alternative_siblings(self, name) -> set[str]:
        parent = self.nodes[name].parent
        if parent is None:
            return set()
        for kind, members in self.nodes[parent].groups:
            if kind == "alternative" and name in members:
                return set(members) - {name}
        return set()

    def _pending(self, chosen, off, forced=()) -> list[dict]:
        """The groups of the product still waiting for a choice: an
        alternative or or group under a node the product has, with no member
        present and some member still possible. A member is present when it
        is chosen, holds a chosen node, or is a node every configuration
        with these decisions has (a parameter its default selects)."""
        active = set(chosen) | set(forced) | {self.root}
        for name in list(active):
            parent = self.nodes[name].parent
            while parent is not None:
                active.add(parent)
                parent = self.nodes[parent].parent
        # Abstract nodes a choice keeps in the product (mandatory ones).
        changed = True
        while changed:
            changed = False
            for name in list(active):
                for kind, members in self.nodes[name].groups:
                    if kind != "mandatory":
                        continue
                    for member in members:
                        if member not in active and not self.nodes[member].package:
                            active.add(member)
                            changed = True
        pending = []
        for name in self.order:
            if name not in active:
                continue
            for kind, members in self.nodes[name].groups:
                if kind not in ("alternative", "or"):
                    continue
                packaged = [m for m in members if self.nodes[m].package]
                if not packaged or any(m in active for m in members):
                    continue
                possible = [m for m in packaged if m not in off]
                if possible:
                    pending.append({"owner": name, "kind": kind, "members": possible})
        return pending

    def completion(self, selected=()) -> list[str]:
        """The smallest product with these decisions (see _smallest)."""
        with self._lock:
            return self._smallest(
                [n for n in self.packaged if n in set(selected or ())]
            )

    def initial(self) -> list[str]:
        """The decisions a page starts with: the smallest product of the
        line, less every feature the rest of it pulls in, so the page shows
        those as required by the choice that needs them."""
        with self._lock:
            product = self._smallest([])
            decided = list(product)
            for name in reversed(product):
                rest = [self.var[d] for d in decided if d != name]
                if not self._solve(rest + [-self.var[name]]):
                    decided.remove(name)
            return decided

    def _smallest(self, decided) -> list[str]:
        """The product with the fewest features that keeps ``decided``, or
        [] when there is none. A tie goes to the features declared first, so
        a group starts on its first member. Weighted MaxSAT (RC2): leaving a
        feature out is a soft clause whose weight makes one feature more
        cost more than any reordering."""
        from pysat.examples.rc2 import RC2
        from pysat.formula import WCNF

        n = len(self.packaged)
        wcnf = WCNF()
        for clause in self._clauses:
            wcnf.append(clause)
        for name in decided:
            wcnf.append([self.var[name]])
        for rank, name in enumerate(self.packaged):
            wcnf.append([-self.var[name]], weight=n * n + 1 + rank)
        with RC2(wcnf) as rc2:
            model = rc2.compute()
        if model is None:
            return []
        chosen = {lit for lit in model if lit > 0}
        return [name for name in self.packaged if self.var[name] in chosen]

    def is_product(self, names) -> bool:
        """Whether exactly these features, and no other with a package, make
        a configuration."""
        with self._lock:
            chosen = set(names)
            return self._solve(
                [self.var[n] if n in chosen else -self.var[n] for n in self.packaged]
            )
