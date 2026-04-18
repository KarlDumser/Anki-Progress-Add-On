from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from aqt import mw, gui_hooks
from aqt.qt import (
    Qt,
    QColor,
    QBrush,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QComboBox,
    QTreeWidget,
    QTreeWidgetItem,
    QDockWidget,
    QPushButton,
    QToolButton,
    QDialog,
    QListWidget,
    QListWidgetItem,
    QHeaderView,
    QMessageBox,
    QPropertyAnimation,
    QEasingCurve,
    QTimer,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QRectF,
    QScrollArea,
)

ADDON_NAME = "Progress Dashboard"
DEFAULT_COLUMN_WIDTHS = {
    "name": 360,
    "status": 120,
}

WHITE_MIN_CARDS = 25
GREEN_MIN_INTERVAL_DAYS = 10
GREEN_MIN_REPS = 2
GREEN_SPECIAL_RATIO = 0.75
LIGHTRED_INDICATOR_SIZE = 19
LIGHTRED_INDICATOR_X_OFFSET = -0.5
LIGHTRED_INDICATOR_Y_OFFSET = 0.0

STATUS_META = {
    "white": {
        "label": "Noch keine Anki-Karten erstellt (weiß)",
        "dot": "⚪",
        "color": "#a0aec0",
    },
    "lightred": {
        "label": "Erste Anki-Karten erstellt (hellrot)",
        "dot": "⬤",
        "color": "#e57373",
    },
    "red": {
        "label": "Anki-Karten erstellt (rot)",
        "dot": "🔴",
        "color": "#c53030",
    },
    "yellow": {
        "label": "Karteikarten teilweise gelernt (gelb)",
        "dot": "🟡",
        "color": "#b7791f",
    },
    "green": {
        "label": "Karteikarten gelernt, prüfungsbereit (grün)",
        "dot": "🟢",
        "color": "#1f9d55",
    },
}

STATUS_CHOICES = ["white", "lightred", "red", "yellow", "green"]


@dataclass
class TreeNode:
    name: str
    full_path: str
    did: Optional[int] = None
    own_status: str = "white"
    children: List["TreeNode"] = field(default_factory=list)


class SegmentedProgressBar(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._total_cards = 0
        self._learned_non_chinese = 0
        self._learned_chinese = 0
        self._display_text = "0% gelernt"
        self._click_handler = None
        self.setMinimumHeight(26)

    def set_click_handler(self, handler) -> None:
        self._click_handler = handler

    def set_data(
        self,
        total_cards: int,
        learned_non_chinese: int,
        learned_chinese: int,
        display_text: str,
    ) -> None:
        self._total_cards = max(0, total_cards)
        self._learned_non_chinese = max(0, learned_non_chinese)
        self._learned_chinese = max(0, learned_chinese)
        self._display_text = display_text
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        rect = self.rect().adjusted(0, 0, -1, -1)
        rectf = QRectF(rect)
        radius = 6.0

        path = QPainterPath()
        path.addRoundedRect(rectf, radius, radius)
        painter.fillPath(path, QColor("#edf2f7"))

        if self._total_cards > 0:
            total_w = rect.width()
            non_chinese_w = int(total_w * (self._learned_non_chinese / self._total_cards))
            chinese_w = int(total_w * (self._learned_chinese / self._total_cards))

            if non_chinese_w + chinese_w > total_w:
                chinese_w = max(0, total_w - non_chinese_w)

            painter.save()
            painter.setClipPath(path)

            if non_chinese_w > 0:
                painter.fillRect(rect.x(), rect.y(), non_chinese_w, rect.height(), QColor("#2b6cb0"))

            if chinese_w > 0:
                painter.fillRect(
                    rect.x() + non_chinese_w,
                    rect.y(),
                    chinese_w,
                    rect.height(),
                    QColor("#d97706"),
                )

            painter.restore()

        painter.setPen(QColor("#d8dee6"))
        painter.drawRoundedRect(rectf, radius, radius)

        painter.setPen(QColor("#1a202c"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._display_text)

    def mousePressEvent(self, event) -> None:
        if callable(self._click_handler):
            self._click_handler()
        super().mousePressEvent(event)


class LightRedIndicatorWidget(QWidget):
    def __init__(
        self,
        diameter: int,
        x_offset: float,
        y_offset: float,
        color: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.diameter = max(8, diameter)
        self.x_offset = x_offset
        self.y_offset = y_offset
        self.color = QColor(color)
        self.setMinimumHeight(24)
        # Allow clicks to pass through to the tree item (for status cycling).
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx = (self.width() / 2.0) + self.x_offset
        cy = (self.height() / 2.0) + self.y_offset
        r = self.diameter / 2.0
        rect = QRectF(cx - r, cy - r, self.diameter, self.diameter)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(self.color)
        painter.drawEllipse(rect)


class EmojiIndicatorWidget(QWidget):
    def __init__(
        self,
        symbol: str,
        color: str,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.symbol = symbol
        self.color = QColor(color)
        self.setMinimumHeight(24)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(self.color)

        font = painter.font()
        font.setPointSizeF(max(12.0, font.pointSizeF() + 1.5))
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.symbol)


dock: Optional[QDockWidget] = None
content_widget: Optional[QWidget] = None


def load_addon_config() -> Dict:
    return mw.addonManager.getConfig(__name__) or {}


def save_addon_config(config: Dict) -> None:
    mw.addonManager.writeConfig(__name__, config)


def load_statuses() -> Dict[str, str]:
    config = load_addon_config()
    raw = config.get("manual_overrides")

    # Backward-compatible migration from the previous config key.
    if not isinstance(raw, dict):
        legacy = config.get("statuses", {})
        raw = legacy if isinstance(legacy, dict) else {}
        config["manual_overrides"] = raw
        config["statuses"] = raw
        save_addon_config(config)

    return {
        key: value
        for key, value in raw.items()
        if isinstance(key, str) and value in STATUS_CHOICES
    }


def save_statuses(statuses: Dict[str, str]) -> None:
    config = load_addon_config()
    cleaned = {
        key: value
        for key, value in statuses.items()
        if isinstance(key, str) and value in STATUS_CHOICES
    }
    config["manual_overrides"] = cleaned
    config["statuses"] = cleaned
    save_addon_config(config)


def reset_manual_statuses(selected_root: Optional[str] = None) -> int:
    statuses = load_statuses()
    before = len(statuses)

    if not selected_root:
        save_statuses({})
        return before

    prefix = f"{selected_root}::"
    filtered = {
        path: status
        for path, status in statuses.items()
        if path != selected_root and not path.startswith(prefix)
    }
    save_statuses(filtered)
    return before - len(filtered)


def load_hidden_paths_by_root() -> Dict[str, List[str]]:
    config = load_addon_config()
    raw = config.get("hidden_paths_by_root", {})
    if not isinstance(raw, dict):
        return {}

    result: Dict[str, List[str]] = {}
    for root, paths in raw.items():
        if not isinstance(root, str) or not isinstance(paths, list):
            continue
        result[root] = [p for p in paths if isinstance(p, str)]
    return result


def save_hidden_paths_by_root(hidden_paths: Dict[str, List[str]]) -> None:
    config = load_addon_config()
    config["hidden_paths_by_root"] = hidden_paths
    save_addon_config(config)


def load_column_widths() -> Dict[str, int]:
    config = load_addon_config()
    raw = config.get("column_widths", {})
    if not isinstance(raw, dict):
        return dict(DEFAULT_COLUMN_WIDTHS)

    name_width = raw.get("name", DEFAULT_COLUMN_WIDTHS["name"])
    status_width = raw.get("status", DEFAULT_COLUMN_WIDTHS["status"])

    if not isinstance(name_width, int):
        name_width = DEFAULT_COLUMN_WIDTHS["name"]
    if not isinstance(status_width, int):
        status_width = DEFAULT_COLUMN_WIDTHS["status"]

    return {
        "name": max(200, name_width),
        "status": max(100, status_width),
    }


def save_column_widths(widths: Dict[str, int]) -> None:
    config = load_addon_config()
    config["column_widths"] = {
        "name": int(widths.get("name", DEFAULT_COLUMN_WIDTHS["name"])),
        "status": int(widths.get("status", DEFAULT_COLUMN_WIDTHS["status"])),
    }
    save_addon_config(config)


def load_expanded_paths() -> List[str]:
    config = load_addon_config()
    raw = config.get("expanded_paths", [])
    if not isinstance(raw, list):
        return []
    return [p for p in raw if isinstance(p, str)]


def save_expanded_paths(paths: List[str]) -> None:
    config = load_addon_config()
    config["expanded_paths"] = sorted(set(paths), key=lambda s: s.lower())
    save_addon_config(config)


def load_show_progress_percent() -> bool:
    config = load_addon_config()
    value = config.get("show_progress_percent", True)
    return bool(value)


def save_show_progress_percent(show_percent: bool) -> None:
    config = load_addon_config()
    config["show_progress_percent"] = bool(show_percent)
    save_addon_config(config)


def load_progress_view_mode() -> str:
    config = load_addon_config()
    mode = config.get("progress_view_mode", "current")
    if mode not in {"current", "estimate"}:
        return "current"
    return mode


def save_progress_view_mode(mode: str) -> None:
    if mode not in {"current", "estimate"}:
        mode = "current"
    config = load_addon_config()
    config["progress_view_mode"] = mode
    save_addon_config(config)


def load_include_chinese_progress() -> bool:
    config = load_addon_config()
    value = config.get("include_chinese_progress", True)
    return bool(value)


def save_include_chinese_progress(include_chinese: bool) -> None:
    config = load_addon_config()
    config["include_chinese_progress"] = bool(include_chinese)
    save_addon_config(config)


def get_all_deck_names() -> List[str]:
    decks = mw.col.decks.all_names_and_ids()

    # Je nach Anki-Version können die Einträge leicht anders aussehen
    names = []
    for item in decks:
        if isinstance(item, dict):
            names.append(item.get("name", ""))
        else:
            try:
                names.append(item.name)
            except Exception:
                try:
                    names.append(item["name"])
                except Exception:
                    pass

    return [n for n in names if n]


def get_deck_name_id_map() -> Dict[str, int]:
    decks = mw.col.decks.all_names_and_ids()
    result: Dict[str, int] = {}

    for item in decks:
        if isinstance(item, dict):
            name = item.get("name")
            did = item.get("id")
        else:
            try:
                name = item.name
            except Exception:
                try:
                    name = item["name"]
                except Exception:
                    name = None

            try:
                did = item.id
            except Exception:
                try:
                    did = item["id"]
                except Exception:
                    did = None

        if isinstance(name, str) and isinstance(did, int):
            result[name] = did

    return result


def get_available_roots(deck_names: List[str]) -> List[str]:
    roots = {name.split("::", 1)[0] for name in deck_names if name}
    return sorted(roots, key=lambda s: s.lower())


def get_selected_root(available_roots: List[str]) -> str:
    if not available_roots:
        return ""

    config = load_addon_config()
    selected = config.get("selected_root", "")
    if selected in available_roots:
        return selected

    selected = available_roots[0]
    config["selected_root"] = selected
    save_addon_config(config)
    return selected


def save_selected_root(root: str) -> None:
    config = load_addon_config()
    config["selected_root"] = root
    save_addon_config(config)


def is_hidden_path(deck_name: str, hidden_paths: List[str]) -> bool:
    for hidden_path in hidden_paths:
        if deck_name == hidden_path or deck_name.startswith(f"{hidden_path}::"):
            return True
    return False


def merge_statuses(statuses: List[str]) -> str:
    if not statuses:
        return "white"

    unique = set(statuses)
    if len(unique) == 1:
        return statuses[0]

    if "red" in unique:
        return "red"

    if "yellow" in unique or "green" in unique:
        return "yellow"

    if "lightred" in unique:
        return "lightred"

    return "white"


def natural_sort_key(text: str) -> List[object]:
    parts = re.split(r"(\d+)", text)
    key: List[object] = []
    for part in parts:
        if part.isdigit():
            key.append(int(part))
        else:
            key.append(part.lower())
    return key


def is_card_moderate(card) -> bool:
    return card.reps >= GREEN_MIN_REPS and card.ivl >= GREEN_MIN_INTERVAL_DAYS


def get_leaf_deck_metrics(
    deck_name: str,
    did: Optional[int],
    cache: Dict[str, Dict[str, int]],
) -> Dict[str, int]:
    cache_key = f"{deck_name}|{did if did is not None else 'none'}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    if did is not None:
        # Exact deck-only query so hidden child decks are not included.
        cids = mw.col.find_cards(f"did:{did}")
    else:
        query_name = deck_name.replace('"', r'\"')
        cids = mw.col.find_cards(f'deck:"{query_name}"')

    total = len(cids)
    learned_once_count = 0
    repeated_twice_count = 0
    moderate_count = 0

    for cid in cids:
        card = mw.col.get_card(cid)
        if card.reps > 0:
            learned_once_count += 1
        if card.reps >= 2:
            repeated_twice_count += 1
        if is_card_moderate(card):
            moderate_count += 1

    result = {
        "total": total,
        "learned_once_count": learned_once_count,
        "repeated_twice_count": repeated_twice_count,
        "moderate_count": moderate_count,
    }
    cache[cache_key] = result
    return result


def resolve_leaf_status(
    deck_name: str,
    did: Optional[int],
    manual_statuses: Dict[str, str],
    metrics_cache: Dict[str, Dict[str, int]],
) -> str:
    metrics = get_leaf_deck_metrics(deck_name, did, metrics_cache)
    total = metrics["total"]

    if total > 0 and metrics["moderate_count"] == total:
        return "green"

    # Sonderregel: Wenn bereits >= 75% stabil gelernt sind, gilt das Deck als gruen.
    if total > 0 and (metrics["moderate_count"] / total) >= GREEN_SPECIAL_RATIO:
        return "green"

    # Hellrot-Sprungregel: Bei kleinen Decks direkt auf gelb, wenn alle Karten
    # mindestens 2 Wiederholungen haben (rot wird dabei uebersprungen).
    if (
        total > 0
        and total < WHITE_MIN_CARDS
        and metrics["repeated_twice_count"] == total
    ):
        return "yellow"

    if total > 0 and metrics["learned_once_count"] == total:
        return "yellow"

    manual = manual_statuses.get(deck_name)
    if manual in STATUS_CHOICES:
        return manual

    if total == 0:
        return "white"

    if total < WHITE_MIN_CARDS:
        return "lightred"

    return "red"


def collect_leaf_nodes(nodes: List[TreeNode]) -> List[TreeNode]:
    leaf_nodes: List[TreeNode] = []
    stack = list(nodes)
    while stack:
        node = stack.pop()
        if node.children:
            stack.extend(node.children)
        else:
            leaf_nodes.append(node)
    return leaf_nodes


def is_chinese_deck_path(path: str, selected_root: str) -> bool:
    parts = path.split("::")
    if selected_root and parts and parts[0] == selected_root:
        parts = parts[1:]
    return any(part.strip().casefold() == "chinesisch" for part in parts)


def is_semester1_deck_path(path: str, selected_root: str) -> bool:
    parts = path.split("::")
    if selected_root and parts and parts[0] == selected_root:
        parts = parts[1:]

    def normalized(value: str) -> str:
        return re.sub(r"[^a-z0-9]", "", value.casefold())

    normalized_parts = [normalized(part) for part in parts]
    return any(part in {"semester1", "sem1"} for part in normalized_parts)


def compute_progress_stats(
    roots: List[TreeNode],
    metrics_cache: Dict[str, Dict[str, int]],
    selected_root: str,
) -> Tuple[int, int, int, int]:
    leaf_nodes = collect_leaf_nodes(roots)
    total_cards = 0
    learned_cards = 0
    chinese_total_cards = 0
    chinese_learned_cards = 0

    for leaf in leaf_nodes:
        metrics = get_leaf_deck_metrics(leaf.full_path, leaf.did, metrics_cache)
        total_cards += metrics["total"]
        learned_cards += metrics["learned_once_count"]

        if is_chinese_deck_path(leaf.full_path, selected_root):
            chinese_total_cards += metrics["total"]
            chinese_learned_cards += metrics["learned_once_count"]

    return learned_cards, total_cards, chinese_learned_cards, chinese_total_cards


def estimate_final_total_cards(
    roots: List[TreeNode],
    metrics_cache: Dict[str, Dict[str, int]],
    selected_root: str,
    include_chinese: bool,
) -> Tuple[int, float]:
    leaf_nodes = collect_leaf_nodes(roots)
    considered_leaf_nodes = [
        leaf for leaf in leaf_nodes if include_chinese or not is_chinese_deck_path(leaf.full_path, selected_root)
    ]

    if not considered_leaf_nodes:
        return 0, 0.0

    # Baseline always comes from Semester-1 leaf decks (independent of current visible semester mix).
    all_deck_names = get_all_deck_names()
    deck_name_id_map = get_deck_name_id_map()

    root_prefix = f"{selected_root}::" if selected_root else ""
    selected_root_decks = [
        name
        for name in all_deck_names
        if (name.startswith(root_prefix) if root_prefix else True)
    ]

    semester1_candidates = [
        name for name in selected_root_decks if is_semester1_deck_path(name, selected_root)
    ]

    semester1_candidate_set = set(semester1_candidates)
    semester1_leaf_names = []
    for name in semester1_candidates:
        child_prefix = f"{name}::"
        has_child = any(
            other != name and other.startswith(child_prefix)
            for other in semester1_candidate_set
        )
        if not has_child:
            semester1_leaf_names.append(name)

    if not include_chinese:
        semester1_leaf_names = [
            name for name in semester1_leaf_names if not is_chinese_deck_path(name, selected_root)
        ]

    semester1_total = 0
    semester1_leaf_count = 0
    for leaf_name in semester1_leaf_names:
        metrics = get_leaf_deck_metrics(leaf_name, deck_name_id_map.get(leaf_name), metrics_cache)
        semester1_total += metrics["total"]
        semester1_leaf_count += 1

    if semester1_leaf_count > 0:
        avg_cards_per_leaf = semester1_total / semester1_leaf_count
    else:
        total_current = 0
        for leaf in considered_leaf_nodes:
            metrics = get_leaf_deck_metrics(leaf.full_path, leaf.did, metrics_cache)
            total_current += metrics["total"]
        avg_cards_per_leaf = total_current / len(considered_leaf_nodes)

    estimated_total = int(round(avg_cards_per_leaf * len(considered_leaf_nodes)))
    return max(0, estimated_total), avg_cards_per_leaf


def node_status(node: TreeNode) -> str:
    if not node.children:
        return node.own_status
    return merge_statuses([node_status(child) for child in node.children])


def sort_tree(nodes: List[TreeNode]) -> None:
    nodes.sort(key=lambda n: natural_sort_key(n.name))
    for node in nodes:
        if node.children:
            sort_tree(node.children)


def compute_name_column_width(roots: List[TreeNode], tree: QTreeWidget) -> int:
    metrics = QFontMetrics(tree.font())
    indentation = tree.indentation()

    # Header and left tree decoration need some extra room.
    longest = metrics.horizontalAdvance("Bereich") + 36

    stack: List[Tuple[TreeNode, int]] = [(node, 0) for node in roots]
    while stack:
        node, depth = stack.pop()
        width = metrics.horizontalAdvance(node.name) + (depth * indentation) + 44
        if width > longest:
            longest = width
        for child in node.children:
            stack.append((child, depth + 1))

    return max(220, min(900, longest))


def build_tree(
    selected_root: str,
    hidden_paths: List[str],
    statuses: Dict[str, str],
    metrics_cache: Dict[str, Dict[str, int]],
) -> List[TreeNode]:
    deck_names = get_all_deck_names()
    deck_name_id_map = get_deck_name_id_map()

    node_map: Dict[str, TreeNode] = {}
    roots: List[TreeNode] = []

    for deck_name in deck_names:
        parts = deck_name.split("::")

        # Nur Decks unterhalb des ausgewaehlten Hauptordners anzeigen
        if not selected_root or parts[0] != selected_root:
            continue

        # Ohne Unterordner gibt es nichts zu visualisieren
        if len(parts) < 2:
            continue

        if is_hidden_path(deck_name, hidden_paths):
            continue

        root_path = parts[0]
        if root_path not in node_map:
            root_node = TreeNode(
                name=parts[0],
                full_path=root_path,
                did=deck_name_id_map.get(root_path),
                own_status=statuses.get(root_path, "white"),
            )
            node_map[root_path] = root_node
            roots.append(root_node)

        for i in range(1, len(parts)):
            current_path = "::".join(parts[: i + 1])
            parent_path = "::".join(parts[:i])

            if current_path not in node_map:
                node = TreeNode(
                    name=parts[i],
                    full_path=current_path,
                    did=deck_name_id_map.get(current_path),
                    own_status=statuses.get(current_path, "white"),
                )
                node_map[current_path] = node
                parent_node = node_map.get(parent_path)
                if parent_node is not None:
                    parent_node.children.append(node)

    sort_tree(roots)

    def apply_leaf_statuses(nodes: List[TreeNode]) -> None:
        for node in nodes:
            if node.children:
                apply_leaf_statuses(node.children)
            else:
                node.own_status = resolve_leaf_status(node.full_path, node.did, statuses, metrics_cache)

    apply_leaf_statuses(roots)
    return roots


def status_color(status: str) -> QColor:
    color = STATUS_META.get(status, STATUS_META["white"])["color"]
    return QColor(color)


def set_item_status(item: QTreeWidgetItem, name: str, status: str, full_path: Optional[str] = None) -> None:
    item.setText(0, name)
    item.setText(1, STATUS_META.get(status, STATUS_META["white"])["dot"])
    item.setForeground(1, QBrush(status_color(status)))
    item.setData(1, Qt.ItemDataRole.UserRole, status)
    item.setTextAlignment(1, Qt.AlignmentFlag.AlignCenter)

    if full_path:
        item.setData(0, Qt.ItemDataRole.UserRole, full_path)


def apply_status_indicator_widget(
    tree: QTreeWidget,
    item: QTreeWidgetItem,
    status: str,
) -> None:
    item.setText(1, "")

    if status == "lightred":
        widget = LightRedIndicatorWidget(
            diameter=LIGHTRED_INDICATOR_SIZE,
            x_offset=LIGHTRED_INDICATOR_X_OFFSET,
            y_offset=LIGHTRED_INDICATOR_Y_OFFSET,
            color=STATUS_META["lightred"]["color"],
            parent=tree,
        )
    else:
        meta = STATUS_META.get(status, STATUS_META["white"])
        widget = EmojiIndicatorWidget(
            symbol=str(meta["dot"]),
            color=str(meta["color"]),
            parent=tree,
        )

    tree.setItemWidget(item, 1, widget)


def _collect_expanded_paths(item: QTreeWidgetItem, expanded_paths: List[str]) -> None:
    path = item.data(0, Qt.ItemDataRole.UserRole)
    if item.isExpanded() and isinstance(path, str):
        expanded_paths.append(path)

    for idx in range(item.childCount()):
        _collect_expanded_paths(item.child(idx), expanded_paths)


def persist_current_tree_state() -> None:
    if content_widget is None:
        return

    tree = content_widget.findChild(QTreeWidget)
    if tree is None:
        return

    expanded_paths: List[str] = []
    for idx in range(tree.topLevelItemCount()):
        _collect_expanded_paths(tree.topLevelItem(idx), expanded_paths)

    save_expanded_paths(expanded_paths)


def get_current_tree_scroll_value() -> Optional[int]:
    if content_widget is None:
        return None

    tree = content_widget.findChild(QTreeWidget)
    if tree is None:
        return None

    return int(tree.verticalScrollBar().value())


def restore_tree_scroll_value(tree: QTreeWidget, previous_scroll_value: Optional[int]) -> None:
    if previous_scroll_value is None:
        return

    def apply_scroll() -> None:
        scroll_bar = tree.verticalScrollBar()
        target = max(0, min(previous_scroll_value, scroll_bar.maximum()))
        scroll_bar.setValue(target)

    # Apply after the tree has completed layout updates.
    QTimer.singleShot(0, apply_scroll)


def _restore_item_expansion(item: QTreeWidgetItem, expanded_set: set[str]) -> bool:
    path = item.data(0, Qt.ItemDataRole.UserRole)
    expand_here = isinstance(path, str) and path in expanded_set

    expand_from_child = False
    for idx in range(item.childCount()):
        if _restore_item_expansion(item.child(idx), expanded_set):
            expand_from_child = True

    should_expand = expand_here or expand_from_child
    item.setExpanded(should_expand)
    return should_expand


def restore_tree_state(tree: QTreeWidget) -> None:
    expanded_set = set(load_expanded_paths())
    if not expanded_set:
        tree.expandToDepth(0)
        return

    for idx in range(tree.topLevelItemCount()):
        _restore_item_expansion(tree.topLevelItem(idx), expanded_set)


class SettingsDialog(QDialog):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{ADDON_NAME} - Einstellungen")
        self.resize(680, 520)

        self.deck_names = get_all_deck_names()
        self.hidden_paths_by_root = load_hidden_paths_by_root()
        self.roots = get_available_roots(self.deck_names)
        self.manual_statuses = load_statuses()

        outer_layout = QVBoxLayout()
        outer_layout.setContentsMargins(8, 8, 8, 8)
        self.setLayout(outer_layout)

        scroll_area = QScrollArea(self)
        scroll_area.setWidgetResizable(True)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer_layout.addWidget(scroll_area)

        scroll_content = QWidget(scroll_area)
        scroll_area.setWidget(scroll_content)

        layout = QVBoxLayout()
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)
        scroll_content.setLayout(layout)

        root_row = QHBoxLayout()
        root_label = QLabel("Hauptordner:")
        self.root_combo_box = QComboBox(self)
        self.root_combo_box.addItems(self.roots)
        if self.roots:
            self.root_combo_box.setCurrentText(get_selected_root(self.roots))
        root_row.addWidget(root_label)
        root_row.addWidget(self.root_combo_box, 1)
        layout.addLayout(root_row)

        hidden_label = QLabel("Unterordner ausblenden (inkl. Unter-Unterordner):")
        layout.addWidget(hidden_label)

        self.hidden_list = QListWidget(self)
        self.hidden_list.setAlternatingRowColors(True)
        self.hidden_list.setMinimumHeight(220)
        self._updating_hidden_items = False
        layout.addWidget(self.hidden_list)

        manual_title = QLabel("Manuelle Farb-Overrides:")
        manual_title.setStyleSheet("font-weight: 600;")
        layout.addWidget(manual_title)

        self.manual_info_label = QLabel("")
        self.manual_info_label.setStyleSheet("color: #4a5568;")
        layout.addWidget(self.manual_info_label)

        self.manual_list = QListWidget(self)
        self.manual_list.setAlternatingRowColors(True)
        self.manual_list.setMinimumHeight(120)
        layout.addWidget(self.manual_list)

        manual_button_row = QHBoxLayout()
        self.reset_root_button = QPushButton("Manuelle Farben für Hauptordner zurücksetzen", self)
        self.reset_all_button = QPushButton("Alle manuellen Farben zurücksetzen", self)
        self.reset_root_button.clicked.connect(self._reset_manual_overrides_for_root)
        self.reset_all_button.clicked.connect(self._reset_manual_overrides_all)
        manual_button_row.addWidget(self.reset_root_button)
        manual_button_row.addWidget(self.reset_all_button)
        layout.addLayout(manual_button_row)

        legend_title = QLabel("Farblegende:")
        legend_title.setStyleSheet("font-weight: 600;")
        layout.addWidget(legend_title)

        for key in STATUS_CHOICES:
            legend_row = QLabel(f"{STATUS_META[key]['dot']}  {STATUS_META[key]['label']}")
            layout.addWidget(legend_row)

        rules_title = QLabel("Regeln für automatische Farben:")
        rules_title.setStyleSheet("font-weight: 600;")
        layout.addWidget(rules_title)

        rules_hint = QLabel(
            "1. Grün: Mindestens 75% der Karten sind stabil gelernt.\n"
            "2. Gelb: Alle Karten wurden mindestens einmal gelernt.\n"
            "3. Rot: Standard, wenn keine der Regeln oben greift.\n"
            "4. Weiß: Weniger als 25 Karten im untersten Deck.\n"
            "5. Manuelle Farbe: Gilt nur, wenn keine Auto-Regel für Grün/Gelb greift."
        )
        rules_hint.setWordWrap(True)
        rules_hint.setStyleSheet("color: #4a5568;")
        layout.addWidget(rules_hint)

        stable_hint = QLabel(
            "Hinweis: 'Stabil gelernt' bedeutet aktuell mindestens 2 Wiederholungen und "
            "ein Intervall von mindestens 10 Tagen pro Karte."
        )
        stable_hint.setWordWrap(True)
        stable_hint.setStyleSheet("color: #4a5568;")
        layout.addWidget(stable_hint)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        save_btn = QPushButton("Speichern", self)
        cancel_btn = QPushButton("Abbrechen", self)
        save_btn.clicked.connect(self._save)
        cancel_btn.clicked.connect(self.reject)
        button_row.addWidget(cancel_btn)
        button_row.addWidget(save_btn)
        layout.addLayout(button_row)

        self.root_combo_box.currentTextChanged.connect(self._reload_hidden_paths)
        self.root_combo_box.currentTextChanged.connect(self._reload_manual_overrides_preview)
        self.hidden_list.itemChanged.connect(self._on_hidden_item_changed)
        if self.roots:
            self._reload_hidden_paths(self.root_combo_box.currentText())
            self._reload_manual_overrides_preview(self.root_combo_box.currentText())

    def _paths_for_root(self, root: str) -> List[str]:
        prefix = f"{root}::"
        candidates = set()

        for deck_name in self.deck_names:
            if not deck_name.startswith(prefix):
                continue
            parts = deck_name.split("::")
            for i in range(2, len(parts) + 1):
                candidates.add("::".join(parts[:i]))

        return sorted(candidates, key=natural_sort_key)

    def _reload_hidden_paths(self, root: str) -> None:
        self._updating_hidden_items = True
        self.hidden_list.clear()
        if not root:
            self._updating_hidden_items = False
            return

        hidden = set(self.hidden_paths_by_root.get(root, []))

        for full_path in self._paths_for_root(root):
            parts = full_path.split("::")
            depth = max(0, len(parts) - 2)
            display_name = f"{'  ' * depth}{parts[-1]}"

            item = QListWidgetItem(display_name)
            item.setData(Qt.ItemDataRole.UserRole, full_path)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                Qt.CheckState.Checked if full_path in hidden else Qt.CheckState.Unchecked
            )
            self.hidden_list.addItem(item)

        self._apply_parent_hide_rules()
        self._updating_hidden_items = False

    def _on_hidden_item_changed(self, _item: QListWidgetItem) -> None:
        if self._updating_hidden_items:
            return
        self._apply_parent_hide_rules()

    def _apply_parent_hide_rules(self) -> None:
        self._updating_hidden_items = True
        items: List[QListWidgetItem] = [self.hidden_list.item(i) for i in range(self.hidden_list.count())]

        explicit_selected = set()
        for item in items:
            path = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(path, str):
                continue
            is_enabled = bool(item.flags() & Qt.ItemFlag.ItemIsEnabled)
            if item.checkState() == Qt.CheckState.Checked and is_enabled:
                explicit_selected.add(path)

        for item in items:
            path = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(path, str):
                continue

            parts = path.split("::")
            has_selected_ancestor = False
            for level in range(1, len(parts)):
                ancestor = "::".join(parts[:level])
                if ancestor in explicit_selected:
                    has_selected_ancestor = True
                    break

            base_flags = item.flags() | Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled
            if has_selected_ancestor:
                item.setFlags(base_flags & ~Qt.ItemFlag.ItemIsEnabled)
                item.setCheckState(Qt.CheckState.Checked)
            else:
                item.setFlags(base_flags)
                item.setCheckState(
                    Qt.CheckState.Checked if path in explicit_selected else Qt.CheckState.Unchecked
                )

        self._updating_hidden_items = False

    def _save(self) -> None:
        selected_root = self.root_combo_box.currentText().strip()
        if not selected_root:
            self.reject()
            return

        hidden_paths = []
        for idx in range(self.hidden_list.count()):
            item = self.hidden_list.item(idx)
            is_enabled = bool(item.flags() & Qt.ItemFlag.ItemIsEnabled)
            if item.checkState() == Qt.CheckState.Checked and is_enabled:
                full_path = item.data(Qt.ItemDataRole.UserRole)
                if isinstance(full_path, str):
                    hidden_paths.append(full_path)

        self.hidden_paths_by_root[selected_root] = sorted(set(hidden_paths), key=lambda s: s.lower())
        save_selected_root(selected_root)
        save_hidden_paths_by_root(self.hidden_paths_by_root)
        self.accept()

    def _reload_manual_overrides_preview(self, root: str) -> None:
        self.manual_statuses = load_statuses()
        self.manual_list.clear()

        if not root:
            self.manual_info_label.setText("Keine manuellen Farben gespeichert.")
            self.reset_root_button.setEnabled(False)
            return

        prefix = f"{root}::"
        entries = []
        for path, status in self.manual_statuses.items():
            if path == root or path.startswith(prefix):
                entries.append((path, status))

        entries.sort(key=lambda item: natural_sort_key(item[0]))
        for path, status in entries:
            relative = path[len(prefix):] if path.startswith(prefix) else path
            label = STATUS_META.get(status, STATUS_META["white"])["label"]
            dot = STATUS_META.get(status, STATUS_META["white"])["dot"]
            self.manual_list.addItem(f"{dot}  {relative} -> {label}")

        total_count = len(self.manual_statuses)
        root_count = len(entries)
        self.manual_info_label.setText(
            f"Gespeichert: {total_count} manuell gesetzte Farben insgesamt, {root_count} im aktuellen Hauptordner."
        )
        self.reset_root_button.setEnabled(root_count > 0)
        self.reset_all_button.setEnabled(total_count > 0)

    def _reset_manual_overrides_for_root(self) -> None:
        root = self.root_combo_box.currentText().strip()
        if not root:
            return

        removed = reset_manual_statuses(root)
        self.manual_statuses = load_statuses()
        self._reload_manual_overrides_preview(root)
        QMessageBox.information(
            self,
            "Manuelle Farben zurückgesetzt",
            f"{removed} manuelle Farbzuweisungen für '{root}' wurden auf Systemlogik zurückgesetzt.",
        )

    def _reset_manual_overrides_all(self) -> None:
        removed = reset_manual_statuses(None)
        self.manual_statuses = load_statuses()
        self._reload_manual_overrides_preview(self.root_combo_box.currentText().strip())
        QMessageBox.information(
            self,
            "Manuelle Farben zurückgesetzt",
            f"{removed} manuelle Farbzuweisungen wurden global auf Systemlogik zurückgesetzt.",
        )


def refresh_panel() -> None:
    persist_current_tree_state()
    previous_scroll_value = get_current_tree_scroll_value()

    if content_widget is None:
        return

    panel = QWidget()
    layout = QVBoxLayout()
    layout.setContentsMargins(8, 8, 8, 8)
    layout.setSpacing(8)
    panel.setLayout(layout)

    deck_names = get_all_deck_names()
    available_roots = get_available_roots(deck_names)
    selected_root = get_selected_root(available_roots)
    hidden_paths_by_root = load_hidden_paths_by_root()
    hidden_paths = hidden_paths_by_root.get(selected_root, [])
    manual_statuses = load_statuses()
    metrics_cache: Dict[str, Dict[str, int]] = {}

    roots = build_tree(selected_root, hidden_paths, manual_statuses, metrics_cache)

    tree = QTreeWidget()
    tree.setColumnCount(2)
    tree.setHeaderLabels(["Bereich", "Status"])
    tree.setIndentation(16)
    tree.setAnimated(True)
    tree.setAlternatingRowColors(True)
    tree.setUniformRowHeights(True)
    tree.setRootIsDecorated(True)
    tree.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    header = tree.header()
    header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
    header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
    header.setStretchLastSection(False)

    widths = load_column_widths()
    name_column_width = compute_name_column_width(roots, tree)
    tree.setColumnWidth(1, widths["status"])
    header.resizeSection(1, widths["status"])

    target_panel_width = name_column_width + widths["status"] + 56
    if dock is not None:
        dock.setMinimumWidth(max(560, target_panel_width))

    def on_section_resized(logical_index: int, _old_size: int, new_size: int) -> None:
        current_widths = load_column_widths()
        if logical_index == 1:
            current_widths["status"] = new_size
        save_column_widths(current_widths)

    header.sectionResized.connect(on_section_resized)

    tree.setStyleSheet(
        """
        QTreeWidget {
            background: #f8fafc;
            border: 1px solid #d8dee6;
            border-radius: 8px;
            font-size: 13px;
            padding: 4px;
        }
        QTreeWidget::item {
            min-height: 28px;
        }
        QTreeWidget::item:selected {
            background: #e2e8f0;
            color: #1a202c;
        }
        QHeaderView::section {
            background: #edf2f7;
            border: none;
            border-bottom: 1px solid #d8dee6;
            padding: 6px;
            font-weight: 600;
        }
        """
    )

    def on_change(value: str, path: str) -> None:
        persist_current_tree_state()
        s = load_statuses()
        s[path] = value
        save_statuses(s)
        refresh_panel()

    def cycle_status(path: str, current_status: str) -> None:
        try:
            idx = STATUS_CHOICES.index(current_status)
        except ValueError:
            idx = 0
        next_status = STATUS_CHOICES[(idx + 1) % len(STATUS_CHOICES)]
        on_change(next_status, path)

    def on_tree_item_clicked(item: QTreeWidgetItem, column: int) -> None:
        if column != 1:
            return
        if item.childCount() > 0:
            return

        path = item.data(0, Qt.ItemDataRole.UserRole)
        current_status = item.data(1, Qt.ItemDataRole.UserRole)
        if not isinstance(path, str) or not isinstance(current_status, str):
            return

        cycle_status(path, current_status)

    def smooth_scroll_after_collapse() -> None:
        scroll_bar = tree.verticalScrollBar()
        previous_value = tree.property("_pd_prev_scroll")
        if not isinstance(previous_value, int):
            previous_value = scroll_bar.value()

        target_value = min(previous_value, scroll_bar.maximum())
        if target_value >= previous_value:
            return

        if target_value == scroll_bar.value() and target_value == 0:
            return

        animation = QPropertyAnimation(scroll_bar, b"value", tree)
        animation.setDuration(220)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.setStartValue(scroll_bar.value())
        animation.setEndValue(target_value)
        tree.setProperty("_pd_scroll_anim", animation)
        animation.start()

    def on_item_collapsed(_item: QTreeWidgetItem) -> None:
        scroll_bar = tree.verticalScrollBar()
        tree.setProperty("_pd_prev_scroll", int(scroll_bar.value()))
        QTimer.singleShot(0, smooth_scroll_after_collapse)

    learned_cards, total_cards, chinese_learned_cards, chinese_total_cards = compute_progress_stats(
        roots,
        metrics_cache,
        selected_root,
    )
    include_chinese = load_include_chinese_progress()

    if include_chinese:
        display_learned_cards = learned_cards
        display_total_cards = total_cards
        display_chinese_learned = chinese_learned_cards
    else:
        display_learned_cards = max(0, learned_cards - chinese_learned_cards)
        display_total_cards = max(0, total_cards - chinese_total_cards)
        display_chinese_learned = 0

    progress_percent = (
        int((display_learned_cards / display_total_cards) * 100) if display_total_cards > 0 else 0
    )
    show_progress_percent = load_show_progress_percent()
    progress_view_mode = load_progress_view_mode()

    estimated_total_cards, estimated_avg = estimate_final_total_cards(
        roots,
        metrics_cache,
        selected_root,
        include_chinese,
    )
    estimated_percent = (
        int((display_learned_cards / estimated_total_cards) * 100)
        if estimated_total_cards > 0
        else 0
    )

    progress_row = QHBoxLayout()
    progress_label = QLabel("Lernfortschritt")
    progress_label.setStyleSheet("font-weight: 600;")

    progress_bar = SegmentedProgressBar(panel)
    if progress_view_mode == "estimate":
        progress_text = (
            f"Prognose: {display_learned_cards} / ~{estimated_total_cards} Karten "
            f"(Ø {estimated_avg:.1f}/Unterordner)"
        )
        if show_progress_percent:
            progress_text = f"{progress_text} ({estimated_percent}%)"
        bar_total_cards = estimated_total_cards
    else:
        progress_text = f"{display_learned_cards} / {display_total_cards} Karten gelernt"
        if show_progress_percent:
            progress_text = f"{progress_text} ({progress_percent}%)"
        bar_total_cards = display_total_cards

    progress_non_chinese = max(0, display_learned_cards - display_chinese_learned)
    progress_bar.set_data(
        total_cards=bar_total_cards,
        learned_non_chinese=progress_non_chinese,
        learned_chinese=display_chinese_learned,
        display_text=progress_text,
    )

    chinese_toggle = QToolButton(panel)
    chinese_toggle.setText("中")
    chinese_toggle.setToolTip(
        "Chinesisch in Progress ein-/ausblenden. Orange im Balken zeigt den gelernten Chinesisch-Anteil."
    )
    chinese_toggle.setFixedSize(28, 28)
    chinese_toggle.setStyleSheet(
        """
        QToolButton {
            border: 1px solid #d8dee6;
            border-radius: 6px;
            font-weight: 700;
            background: #f7fafc;
        }
        QToolButton:hover {
            background: #edf2f7;
        }
        """
    )
    if include_chinese:
        chinese_toggle.setStyleSheet(
            """
            QToolButton {
                border: 1px solid #b7791f;
                border-radius: 6px;
                font-weight: 700;
                color: #7b341e;
                background: #fef3c7;
            }
            QToolButton:hover {
                background: #fde68a;
            }
            """
        )

    def toggle_chinese_in_progress() -> None:
        save_include_chinese_progress(not load_include_chinese_progress())
        refresh_panel()

    chinese_toggle.clicked.connect(toggle_chinese_in_progress)

    percent_toggle = QToolButton(panel)
    percent_toggle.setText("%")
    percent_toggle.setToolTip("Prozentanzeige im Lernfortschritt ein-/ausblenden")
    percent_toggle.setFixedSize(28, 28)
    percent_toggle.setStyleSheet(
        """
        QToolButton {
            border: 1px solid #d8dee6;
            border-radius: 6px;
            font-weight: 700;
            background: #f7fafc;
        }
        QToolButton:hover {
            background: #edf2f7;
        }
        """
    )
    if show_progress_percent:
        percent_toggle.setStyleSheet(
            """
            QToolButton {
                border: 1px solid #2b6cb0;
                border-radius: 6px;
                font-weight: 700;
                color: #1a365d;
                background: #bee3f8;
            }
            QToolButton:hover {
                background: #90cdf4;
            }
            """
        )

    def toggle_show_percent() -> None:
        save_show_progress_percent(not load_show_progress_percent())
        refresh_panel()

    mode_toggle = QToolButton(panel)
    mode_toggle.setText("≈")
    mode_toggle.setToolTip("Zwischen aktuellem und Prognose-Fortschritt wechseln")
    mode_toggle.setFixedSize(28, 28)
    mode_toggle.setStyleSheet(
        """
        QToolButton {
            border: 1px solid #d8dee6;
            border-radius: 6px;
            font-weight: 700;
            background: #f7fafc;
        }
        QToolButton:hover {
            background: #edf2f7;
        }
        """
    )
    if progress_view_mode == "estimate":
        mode_toggle.setStyleSheet(
            """
            QToolButton {
                border: 1px solid #2f855a;
                border-radius: 6px;
                font-weight: 700;
                color: #22543d;
                background: #c6f6d5;
            }
            QToolButton:hover {
                background: #9ae6b4;
            }
            """
        )

    def toggle_progress_view_mode() -> None:
        save_progress_view_mode(
            "estimate" if load_progress_view_mode() == "current" else "current"
        )
        refresh_panel()

    mode_toggle.clicked.connect(toggle_progress_view_mode)
    percent_toggle.clicked.connect(toggle_show_percent)
    progress_bar.set_click_handler(None)

    progress_row.addWidget(progress_label)
    progress_row.addWidget(progress_bar, 1)
    progress_row.addWidget(chinese_toggle)
    progress_row.addWidget(mode_toggle)
    progress_row.addWidget(percent_toggle)
    layout.addLayout(progress_row)

    control_row = QHBoxLayout()
    root_label_text = selected_root if selected_root else "Kein Hauptordner"
    root_label = QLabel(f"Hauptordner: {root_label_text}")
    root_label.setStyleSheet("font-weight: 600;")

    settings_button = QToolButton(panel)
    settings_button.setText("⚙")
    settings_button.setToolTip("Einstellungen")
    settings_button.setStyleSheet(
        """
        QToolButton {
            background: #edf2f7;
            border: 1px solid #d8dee6;
            border-radius: 6px;
            padding: 4px 8px;
            font-size: 14px;
        }
        QToolButton:hover {
            background: #e2e8f0;
        }
        """
    )

    def open_settings() -> None:
        dialog = SettingsDialog(panel)
        if dialog.exec():
            refresh_panel()

    settings_button.clicked.connect(open_settings)

    refresh_button = QPushButton("Refresh")
    refresh_button.setFixedHeight(30)
    refresh_button.clicked.connect(refresh_panel)
    refresh_button.setStyleSheet(
        """
        QPushButton {
            background: #2b6cb0;
            color: white;
            border: none;
            border-radius: 6px;
            padding: 4px 12px;
            font-weight: 600;
        }
        QPushButton:hover {
            background: #2c5282;
        }
        """
    )

    control_row.addWidget(root_label)
    control_row.addStretch(1)
    control_row.addWidget(settings_button)
    control_row.addWidget(refresh_button)
    layout.addLayout(control_row)

    if not available_roots:
        empty_label = QLabel("Keine Decks gefunden. Bitte zuerst Decks in Anki anlegen.")
        layout.addWidget(empty_label)
        outer_layout = content_widget.layout()
        while outer_layout.count():
            item = outer_layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        outer_layout.addWidget(panel)
        return

    def add_tree_item(parent_item: QTreeWidgetItem, node: TreeNode, depth: int) -> None:
        item = QTreeWidgetItem(parent_item)
        current_status = node_status(node)
        set_item_status(item, node.name, current_status, node.full_path)
        apply_status_indicator_widget(tree, item, current_status)

        if depth == 0:
            font = item.font(0)
            font.setBold(True)
            item.setFont(0, font)

        if not node.children:
            item.setToolTip(1, "Klicken: nächste Farbe")
            return

        for child in node.children:
            add_tree_item(item, child, depth + 1)

    for root in roots:
        root_item = QTreeWidgetItem(tree)
        root_status = node_status(root)
        set_item_status(root_item, root.name, root_status, root.full_path)
        apply_status_indicator_widget(tree, root_item, root_status)
        root_font = root_item.font(0)
        root_font.setBold(True)
        root_item.setFont(0, root_font)

        for child in root.children:
            add_tree_item(root_item, child, 1)

    tree.itemClicked.connect(on_tree_item_clicked)
    tree.itemCollapsed.connect(on_item_collapsed)

    restore_tree_state(tree)
    restore_tree_scroll_value(tree, previous_scroll_value)
    layout.addWidget(tree)

    outer_layout = content_widget.layout()
    while outer_layout.count():
        item = outer_layout.takeAt(0)
        widget = item.widget()
        if widget:
            widget.deleteLater()

    outer_layout.addWidget(panel)


def setup_dock() -> None:
    global dock, content_widget

    if dock is not None:
        return

    dock = QDockWidget("Study Progress", mw)
    dock.setObjectName("StudyProgressDock")
    dock.setMinimumWidth(420)

    content_widget = QWidget()
    content_widget.setMinimumWidth(400)
    content_layout = QVBoxLayout()
    content_layout.setContentsMargins(4, 4, 4, 4)
    content_widget.setLayout(content_layout)

    dock.setWidget(content_widget)
    mw.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)

    refresh_panel()


def on_main_window_did_init() -> None:
    setup_dock()


gui_hooks.main_window_did_init.append(on_main_window_did_init)