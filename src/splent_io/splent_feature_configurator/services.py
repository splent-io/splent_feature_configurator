"""ConfiguratorService — the UVL configurator behind the marketplace.

Given an SPL from the marketplace index, it lets a caller pick a set of
features and validates the selection against the SPL variability model
(mandatory features, requires-constraints, alternative groups) without any
external solver. For a valid selection it produces the exact ``splent``
commands that build the product.

The marketplace index is obtained through a SOFT dependency on the
marketplace feature (``MarketplaceService`` via the service locator). When
that feature is absent the service degrades gracefully and reads the index
itself: local cache first, then ``SPLENT_INDEX_URL``.
"""

import json
import keyword
import os
import re
from pathlib import Path

from flask import current_app, has_app_context

INDEX_SCHEMA = 1
INDEX_URL_ENV = "SPLENT_INDEX_URL"
WORKSPACE_ENV = "WORKING_DIR"
DEFAULT_WORKSPACE = "/workspace"
DEFAULT_ORG = "splent-io"
DEFAULT_PRODUCT_NAME = "my_app"

# Values from the index end up in commands a person pastes into a shell, so
# only plain DOIs and version tags are emitted, never anything a shell would
# read as more than one word.
_DOI_RE = re.compile(r"10\.\d{4,9}/[A-Za-z0-9._/:-]+")
_VERSION_RE = re.compile(r"v?\d+(\.\d+)*([.+-][A-Za-z0-9.]+)*")

# Names splent product:create refuses besides a non-identifier: those of the
# SPLENT repositories themselves (splent_cli utils/template_drift.py). The
# configurator cannot import the CLI, so it keeps the same list.
_RESERVED_NAMES = frozenset({"splent_framework", "splent_cli", "splent_docs"})
_RESERVED_PREFIXES = ("splent_feature_", "splent_spl_")


class ConfiguratorService:
    """Plain service (no DB): index access + variability validation."""

    # ── Marketplace index (soft dependency) ───────────────────────────

    def get_index(self) -> dict | None:
        """Best marketplace index available, or ``None``.

        Order: marketplace feature → local cache → ``SPLENT_INDEX_URL``.
        """
        for source in (
            self._index_from_marketplace,
            self._index_from_cache,
            self._index_from_url,
        ):
            index = source()
            if index is not None:
                return index
        return None

    def _index_from_marketplace(self) -> dict | None:
        """Ask the marketplace feature for the index, if it is installed.

        SOFT dependency: the marketplace feature may not be part of the
        product (or may still be booting), so every failure — service not
        registered, no request context, missing method — degrades to the
        local fallbacks instead of breaking the configurator.
        """
        try:
            from splent_framework.services.service_locator import service_proxy

            marketplace_service = service_proxy("MarketplaceService")
            for method_name in ("get_index", "index"):
                method = getattr(marketplace_service, method_name, None)
                if callable(method):
                    index = method()
                    if self._is_index(index):
                        return index
        except Exception:
            return None
        return None

    def _cache_path(self) -> Path:
        workspace = os.getenv(WORKSPACE_ENV, DEFAULT_WORKSPACE)
        return Path(workspace) / ".splent_cache" / "marketplace" / "index.json"

    def _index_from_cache(self) -> dict | None:
        try:
            data = json.loads(self._cache_path().read_text())
        except (OSError, ValueError):
            return None
        return data if self._is_index(data) else None

    def _index_from_url(self) -> dict | None:
        url = current_app.config.get(INDEX_URL_ENV) if has_app_context() else None
        if not url:
            return None
        import urllib.error
        import urllib.request

        request = urllib.request.Request(
            url, headers={"User-Agent": "splent-feature-configurator"}
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.loads(response.read().decode())
        except (urllib.error.URLError, TimeoutError, ValueError):
            return None
        if not self._is_index(data):
            return None
        try:  # best-effort: next request is instant and works offline
            path = self._cache_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        except OSError:
            pass
        return data

    @staticmethod
    def _is_index(data) -> bool:
        return isinstance(data, dict) and data.get("schema") == INDEX_SCHEMA

    # ── SPL queries ───────────────────────────────────────────────────

    def list_spls(self) -> list[dict]:
        """SPL summaries for the chooser page."""
        index = self.get_index() or {}
        summaries = []
        for spl in index.get("spls", []):
            model = spl.get("model") or {}
            summaries.append(
                {
                    "name": spl.get("name"),
                    "description": spl.get("description", ""),
                    "has_model": bool(model.get("features")),
                    "feature_count": len(model.get("features") or {}),
                }
            )
        return summaries

    def get_spl(self, name: str) -> dict | None:
        index = self.get_index() or {}
        for spl in index.get("spls", []):
            if spl.get("name") == name:
                return spl
        return None

    def index_feature_shorts(self) -> set[str]:
        """Short names of the features published in the marketplace index.

        An SPL model may reference features that are not published in the
        index (e.g. only available on GitHub/PyPI); callers use this set to
        mark them as *external* instead of linking to a missing detail page.
        """
        index = self.get_index() or {}
        return {
            feature.get("short")
            for feature in index.get("features") or []
            if isinstance(feature, dict) and feature.get("short")
        }

    def feature_catalog(self, index: dict | None = None) -> dict:
        """What the index says about each published feature, by short name.

        ``{short: {"description": str, "version": str | None}}``, the version
        without its leading ``v``. The page shows both beside each option, so
        a developer sees what a feature does and which release they would get
        without leaving the configurator. Entries that are not dictionaries,
        or carry no short name, are skipped.
        """
        index = (index if index is not None else self.get_index()) or {}
        catalog = {}
        for feature in index.get("features") or []:
            if not isinstance(feature, dict) or not feature.get("short"):
                continue
            version = str(
                feature.get("project_version") or feature.get("version") or ""
            ).strip()
            description = feature.get("description")
            catalog[str(feature["short"])] = {
                "description": description if isinstance(description, str) else "",
                "version": version.lstrip("vV") or None,
            }
        return catalog

    def feature_tree(
        self,
        model: dict,
        known_shorts: set[str] | None = None,
        catalog: dict | None = None,
    ) -> dict:
        """Shape the flat model into what the configurator page renders.

        Returns ``{"mandatory": [...], "optional": [...], "groups": [...]}``
        where each feature dict carries ``short`` plus its index attributes,
        and each group carries ``owner``, ``kind``, ``members`` and
        ``required`` (True when its members sit under ``mandatory``).

        When ``known_shorts`` is given, every feature also carries
        ``external``: True for model features absent from the index. When
        ``catalog`` is given (see :meth:`feature_catalog`), every feature
        carries the ``description`` and ``version`` the index publishes for
        it, empty for one the index does not have.
        """
        features = model.get("features") or {}

        def entry(short: str) -> dict:
            info = {"short": short, **features[short]}
            if known_shorts is not None:
                info["external"] = short not in known_shorts
            if catalog is not None:
                published = catalog.get(short) or {}
                info["description"] = published.get("description") or ""
                info["version"] = published.get("version")
            return info

        groups = []
        grouped: set[str] = set()
        for group in model.get("alternative_groups") or []:
            members = [m for m in group.get("members", []) if m in features]
            grouped.update(members)
            groups.append(
                {
                    "owner": group.get("owner"),
                    "kind": group.get("kind", "alternative"),
                    "members": [entry(m) for m in members],
                    "required": any(
                        features[m].get("presence") == "mandatory" for m in members
                    ),
                }
            )
        mandatory, optional = [], []
        for short, info in features.items():
            if short in grouped:
                continue
            bucket = mandatory if info.get("presence") == "mandatory" else optional
            bucket.append(entry(short))
        return {"mandatory": mandatory, "optional": optional, "groups": groups}

    # ── Variability validation (own logic, no solver, no network) ─────

    def validate_selection(self, model: dict, selected: list[str]) -> dict:
        """Validate ``selected`` against the SPL model.

        Applies, in order:

        1. Mandatory features outside alternative groups are always part of
           the product (auto-added when missing).
        2. Transitive closure of the requires-constraints ``a => b``
           (auto-adds every implied feature).
        3. Alternative groups: an ``alternative`` group admits at most one
           member; a required group (members under ``mandatory``) admits no
           empty choice.

        Returns ``{"selection_valid", "selection", "auto_added",
        "violations"}`` where violations are structured dicts
        (``code`` + context) so callers can translate them.
        """
        features = model.get("features") or {}
        violations: list[dict] = []
        auto_added: list[str] = []
        chosen: set[str] = set()

        for short in selected or []:
            if short in features:
                chosen.add(short)
            else:
                violations.append({"code": "unknown_feature", "feature": short})

        grouped = {
            member
            for group in model.get("alternative_groups") or []
            for member in group.get("members", [])
        }

        # 1. mandatory features (outside groups) are always included
        for short, info in features.items():
            if (
                info.get("presence") == "mandatory"
                and short not in grouped
                and short not in chosen
            ):
                chosen.add(short)
                auto_added.append(short)

        # 2. transitive closure of a => b constraints
        constraints = [
            pair for pair in (model.get("constraints") or []) if len(pair) == 2
        ]
        for a, b in constraints:
            if b not in features:
                violations.append(
                    {
                        "code": "unknown_constraint_target",
                        "feature": b,
                        "required_by": a,
                    }
                )
        applicable = [(a, b) for a, b in constraints if b in features]
        changed = True
        while changed:
            changed = False
            for a, b in applicable:
                if a in chosen and b not in chosen:
                    chosen.add(b)
                    auto_added.append(b)
                    changed = True

        # 3. alternative groups
        for group in model.get("alternative_groups") or []:
            members = [m for m in group.get("members", []) if m in features]
            chosen_members = [m for m in members if m in chosen]
            required = any(features[m].get("presence") == "mandatory" for m in members)
            if (
                group.get("kind", "alternative") == "alternative"
                and len(chosen_members) > 1
            ):
                violations.append(
                    {
                        "code": "group_conflict",
                        "group": group.get("owner"),
                        "features": chosen_members,
                    }
                )
            if required and not chosen_members:
                violations.append(
                    {
                        "code": "group_required",
                        "group": group.get("owner"),
                        "features": members,
                    }
                )

        return {
            "selection_valid": not violations,
            # final selection in model declaration order (mandatory first)
            "selection": [s for s in features if s in chosen],
            "auto_added": auto_added,
            "violations": violations,
        }

    # ── Command generation ────────────────────────────────────────────

    def commands_for(
        self,
        spl_name: str,
        model: dict,
        selection: list[str],
        product_name: str,
        spl_doi: str | None = None,
        versions: dict | None = None,
        requires: dict | None = None,
    ) -> list[str]:
        """The exact splent commands that build the configured product.

        The recipe is pasted as one block, so it works from any state and no
        line prompts. It starts detached, because product:create refuses to
        run with a product selected. It passes the SPL's DOI when the index
        has one, because an empty workspace has no other way to find the
        model. Every feature:install says how to install, so none of them
        asks: a feature with a released version is pinned to it, and one the
        index knows no version of (a --local build) is cloned editable.
        feature:install also asks before installing a required feature the
        product lacks, so each feature is installed after every selected
        feature it requires (see :meth:`install_order`).
        ``versions`` maps ``(org, package)`` to the latest tag, as built by
        :meth:`feature_versions`, and ``requires`` maps it to the short names
        the feature's contract requires, as built by :meth:`feature_requires`.
        """
        features = model.get("features") or {}
        versions = versions or {}
        name = self.normalize_product_name(product_name)
        create = f"splent product:create {name} --spl {spl_name}"
        doi = str(spl_doi or "").strip()
        if _DOI_RE.fullmatch(doi):
            create += f" --spl-doi {doi}"
        commands = [
            "splent product:deselect",
            create,
            f"splent product:select {name}",
        ]
        for short in self.install_order(model, selection, requires):
            info = features.get(short) or {}
            package = info.get("package")
            if not package:
                continue
            org = info.get("org") or DEFAULT_ORG
            # feature:install clones the repo when it is not in the workspace
            # yet (feature:add only registers already-cloned editable repos),
            # so the recipe works for marketplace users starting from scratch.
            version = str(versions.get(self._feature_key(org, package)) or "")
            if _VERSION_RE.fullmatch(version):
                mode = f"--pinned --version {version}"
            else:
                mode = "--editable"
            commands.append(f"splent feature:install {org}/{package} {mode}")
        commands.append("splent product:resolve")
        commands.append("splent product:derive --dev")
        return commands

    def install_order(
        self, model: dict, selection: list[str], requires: dict | None = None
    ) -> list[str]:
        """``selection`` with every feature after the selected ones it requires.

        A feature requires the targets of its ``a => b`` model constraints and
        the features its contract lists in the index (``requires``). Each
        feature is preceded by its missing requirements, in declaration
        order, so the order changes only where a requirement forces it. A
        requirement cycle is broken at the feature already being placed.
        """
        features = model.get("features") or {}
        chosen = set(selection)
        deps: dict[str, list[str]] = {short: [] for short in selection}
        for pair in model.get("constraints") or []:
            if len(pair) == 2 and pair[0] in chosen and pair[1] in chosen:
                deps[pair[0]].append(pair[1])
        for short in selection:
            info = features.get(short) or {}
            if not info.get("package"):
                continue
            key = self._feature_key(info.get("org") or DEFAULT_ORG, info["package"])
            for dep in (requires or {}).get(key) or []:
                if dep in chosen and dep != short:
                    deps[short].append(dep)
        position = {short: i for i, short in enumerate(selection)}

        ordered: list[str] = []
        placed: set[str] = set()
        visiting: set[str] = set()

        def place(short: str) -> None:
            if short in placed or short in visiting:
                return
            visiting.add(short)
            for dep in sorted(set(deps[short]), key=position.__getitem__):
                place(dep)
            visiting.discard(short)
            placed.add(short)
            ordered.append(short)

        for short in selection:
            place(short)
        return ordered

    @staticmethod
    def _feature_key(org: str, package: str) -> tuple[str, str]:
        """Index key for a feature: the org matches in either spelling."""
        return ((org or "").strip().lower().replace("_", "-"), package)

    def feature_versions(self, index: dict | None = None) -> dict:
        """Latest released tag of every feature in the index, by (org, package)."""
        index = (index if index is not None else self.get_index()) or {}
        versions = {}
        for feature in index.get("features") or []:
            if not isinstance(feature, dict) or not feature.get("repo"):
                continue
            if feature.get("version"):
                key = self._feature_key(feature.get("org"), feature["repo"])
                versions[key] = feature["version"]
        return versions

    def feature_requires(self, index: dict | None = None) -> dict:
        """Features each index entry's contract requires, by (org, package)."""
        index = (index if index is not None else self.get_index()) or {}
        requires = {}
        for feature in index.get("features") or []:
            if not isinstance(feature, dict) or not feature.get("repo"):
                continue
            needed = (feature.get("requires") or {}).get("features") or []
            if isinstance(needed, list) and needed:
                key = self._feature_key(feature.get("org"), feature["repo"])
                requires[key] = [str(dep) for dep in needed]
        return requires

    @staticmethod
    def normalize_product_name(name: str) -> str:
        """The nearest name splent product:create accepts.

        The CLI takes a lowercase Python identifier that is not a keyword and
        not the name of a SPLENT repository. Anything else is rewritten into
        one, and :meth:`validate` reports the rewrite so the page can say so.
        """
        slug = re.sub(r"[^a-z0-9_]+", "_", (name or "").strip().lower()).strip("_")
        if not slug:
            return DEFAULT_PRODUCT_NAME
        if slug[0].isdigit():
            slug = f"app_{slug}"
        if keyword.iskeyword(slug):
            slug = f"{slug}_app"
        if slug in _RESERVED_NAMES or slug.startswith(_RESERVED_PREFIXES):
            slug = f"my_{slug}"
        return slug

    # ── Entry point used by the routes ────────────────────────────────

    def validate(
        self, spl_name: str, selected: list[str], product_name: str = ""
    ) -> dict | None:
        """Full validation for one SPL. ``None`` when the SPL is unknown."""
        spl = self.get_spl(spl_name)
        model = (spl or {}).get("model") or {}
        if not model.get("features"):
            return None
        result = self.validate_selection(model, selected)
        # The name the commands use, and whether it differs from what was
        # typed, so the page can tell the user instead of rewriting silently.
        result["product_name"] = self.normalize_product_name(product_name)
        result["product_name_changed"] = result["product_name"] != (
            (product_name or "").strip()
        )
        uvl = (spl or {}).get("uvl")
        index = self.get_index() if result["selection_valid"] else None
        result["commands"] = (
            self.commands_for(
                spl_name,
                model,
                result["selection"],
                product_name,
                spl_doi=uvl.get("doi") if isinstance(uvl, dict) else None,
                versions=self.feature_versions(index),
                requires=self.feature_requires(index),
            )
            if result["selection_valid"]
            else []
        )
        return result
