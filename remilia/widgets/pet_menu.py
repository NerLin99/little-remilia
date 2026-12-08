"""Context menu for the desktop pet."""
from __future__ import annotations

from PySide6.QtGui import QAction, QActionGroup
from PySide6.QtWidgets import QInputDialog, QMenu

from remilia.preferences import AUTO_DRAW_PRESETS, REST_INTERVAL_PRESETS
from remilia.state import AgentStatus, FollowMode

SCALE_PRESETS = (0.5, 0.75, 1.0, 1.25, 1.5, 2.0)

MENU_STYLE = (
    "QMenu { background: #2a2230; color: #f5e9ef; border: 1px solid #8a3a55; }"
    "QMenu::item:selected { background: #6b2a40; }"
    "QMenu::indicator:checked { background: #c45a78; border-radius: 2px; }"
)


def _toggle(label: str, checked: bool, parent) -> QAction:
    action = QAction(label, parent)
    action.setCheckable(True)
    action.setChecked(checked)
    return action


class PetMenu(QMenu):
    def __init__(self, pet) -> None:
        super().__init__(pet)
        self.pet = pet
        self.setStyleSheet(MENU_STYLE)
        self._populate()

    def _populate(self) -> None:
        pet = self.pet
        act_draw = QAction("画画", self)
        act_reset = QAction("重置位置和大小", self)

        act_top = _toggle("始终置顶", pet.always_on_top, self)
        act_top.setToolTip("在每个桌面 Space 保持在最前")
        act_precise_hit = _toggle("透明区域点击穿透", pet.precise_hit_area, self)
        act_precise_hit.setToolTip("只让角色可见像素接收鼠标操作")

        act_quiet = _toggle("安静模式", pet.quiet_mode, self)
        act_quiet.setToolTip("暂停主动问候、提醒、随机动作和自动画画")
        act_launch_greeting = _toggle("启动时问候", pet.launch_greeting, self)
        act_welcome = _toggle("离开回来打招呼", pet.welcome_back, self)
        act_welcome.setToolTip("锁屏或唤醒后说「欢迎回来」")
        act_auto = _toggle("自动画画", pet.auto_draw, self)
        act_auto.setToolTip("隔一段时间自己掏笔画画")
        act_rest = _toggle(
            f"休息提醒（每 {pet.rest_interval_min} 分钟）",
            pet.rest_reminder,
            self,
        )
        act_rest.setToolTip("久坐后轻声提醒你休息")

        auto_interval_menu = QMenu("自动画画间隔", self)
        auto_interval_menu.setStyleSheet(MENU_STYLE)
        auto_group = QActionGroup(auto_interval_menu)
        auto_group.setExclusive(True)
        for minimum, maximum in AUTO_DRAW_PRESETS:
            action = _toggle(f"{minimum}–{maximum} 分钟", False, auto_interval_menu)
            action.setChecked(
                (minimum, maximum)
                == (pet.auto_draw_min_min, pet.auto_draw_max_min)
            )
            action.triggered.connect(
                lambda _checked=False, low=minimum, high=maximum: pet.set_auto_draw_range(
                    low, high
                )
            )
            auto_group.addAction(action)
            auto_interval_menu.addAction(action)

        rest_interval_menu = QMenu("休息提醒间隔", self)
        rest_interval_menu.setStyleSheet(MENU_STYLE)
        rest_group = QActionGroup(rest_interval_menu)
        rest_group.setExclusive(True)
        for minutes in REST_INTERVAL_PRESETS:
            action = _toggle(f"{minutes} 分钟", minutes == pet.rest_interval_min, rest_interval_menu)
            action.triggered.connect(
                lambda _checked=False, value=minutes: pet.set_rest_interval(value)
            )
            rest_group.addAction(action)
            rest_interval_menu.addAction(action)

        size_menu = QMenu("桌宠大小", self)
        size_menu.setStyleSheet(MENU_STYLE)
        size_group = QActionGroup(size_menu)
        size_group.setExclusive(True)
        for scale in SCALE_PRESETS:
            action = _toggle(f"{int(round(scale * 100))}%", abs(pet.scale - scale) < 1e-6, size_menu)
            action.triggered.connect(
                lambda _checked=False, value=scale: pet.set_scale(value)
            )
            size_group.addAction(action)
            size_menu.addAction(action)
        size_menu.addSeparator()
        act_custom_scale = QAction("自定义大小…", self)
        act_custom_scale.triggered.connect(self._ask_custom_scale)
        size_menu.addAction(act_custom_scale)

        act_about = QAction("关于", self)
        act_diagnostics = QAction("复制诊断信息", self)
        act_quit = QAction("退出", self)

        act_draw.triggered.connect(pet.start_drawing)
        act_reset.triggered.connect(pet.reset_pose)
        act_top.triggered.connect(pet.set_always_on_top)
        act_precise_hit.triggered.connect(pet.set_precise_hit_area)
        act_quiet.triggered.connect(pet.set_quiet_mode)
        act_launch_greeting.triggered.connect(pet.set_launch_greeting)
        act_welcome.triggered.connect(pet.set_welcome_back)
        act_auto.triggered.connect(pet.set_auto_draw)
        act_rest.triggered.connect(pet.set_rest_reminder)
        act_about.triggered.connect(pet.show_about)
        act_diagnostics.triggered.connect(pet.copy_diagnostics)
        act_quit.triggered.connect(pet.quit_app)

        self.addAction(act_draw)
        self.addAction(act_reset)
        self.addMenu(size_menu)
        self.addSeparator()
        self.addAction(act_top)
        self.addAction(act_precise_hit)
        self.addSeparator()
        self.addAction(act_quiet)
        self.addAction(act_launch_greeting)
        self.addAction(act_welcome)
        self.addAction(act_auto)
        self.addMenu(auto_interval_menu)
        self.addAction(act_rest)
        self.addMenu(rest_interval_menu)
        self.addSeparator()
        self.addMenu(self._follow_menu())
        self.addMenu(self._simulate_menu())
        self.addSeparator()
        self.addAction(act_about)
        self.addAction(act_diagnostics)
        self.addAction(act_quit)

    def _ask_custom_scale(self) -> None:
        pet = self.pet
        current = int(round(pet.scale * 100))
        value, ok = QInputDialog.getInt(
            pet, "桌宠大小", "输入缩放比例（40–250）：", current, 40, 250, 1
        )
        if ok:
            pet.set_scale(value / 100.0)

    def _follow_menu(self) -> QMenu:
        pet = self.pet
        store = pet._agent_store
        menu = QMenu("跟随 Agent", self)
        menu.setStyleSheet(MENU_STYLE)
        group = QActionGroup(menu)
        group.setExclusive(True)
        options = (
            (FollowMode.BOTH, "同时跟随"),
            (FollowMode.CURSOR, "只跟随 Cursor"),
            (FollowMode.CODEX, "只跟随 Codex"),
            (FollowMode.DSH, "只跟随 DSH"),
            (FollowMode.OFF, "关闭跟随"),
        )
        for mode, label in options:
            action = _toggle(label, store.follow is mode, menu)
            action.triggered.connect(
                lambda _checked=False, value=mode: pet.set_follow_mode(value)
            )
            group.addAction(action)
            menu.addAction(action)

        pin_menu = QMenu("固定项目", menu)
        pin_menu.setStyleSheet(MENU_STYLE)
        pin_group = QActionGroup(pin_menu)
        pin_group.setExclusive(True)
        none_action = _toggle("不固定", not store.pinned_project, pin_menu)
        none_action.triggered.connect(lambda _checked=False: pet.set_pinned_project(""))
        pin_group.addAction(none_action)
        pin_menu.addAction(none_action)
        for project, label in store.project_choices():
            action = _toggle(label, store.pinned_project == project, pin_menu)
            action.triggered.connect(
                lambda _checked=False, value=project: pet.set_pinned_project(value)
            )
            pin_group.addAction(action)
            pin_menu.addAction(action)
        menu.addSeparator()
        menu.addMenu(pin_menu)
        act_ack = QAction("标记本轮已查看", menu)
        act_ack.triggered.connect(pet.acknowledge_agent_ready)
        menu.addAction(act_ack)
        return menu

    def _simulate_menu(self) -> QMenu:
        pet = self.pet
        menu = QMenu("模拟 Agent", self)
        menu.setStyleSheet(MENU_STYLE)
        options = (
            (AgentStatus.RUNNING, "运行中"),
            (AgentStatus.WAITING, "等待确认"),
            (AgentStatus.READY, "本轮结束"),
            (AgentStatus.FAILED, "发生错误"),
            (AgentStatus.INTERRUPTED, "已中断"),
            (AgentStatus.IDLE, "待命"),
        )
        for status, label in options:
            action = QAction(label, menu)
            action.triggered.connect(
                lambda _checked=False, value=status: pet.simulate_agent(value)
            )
            menu.addAction(action)
        stale_action = QAction("状态待同步", menu)
        stale_action.triggered.connect(
            lambda _checked=False: pet.simulate_agent(AgentStatus.RUNNING, stale=True)
        )
        menu.addAction(stale_action)
        menu.addSeparator()
        act_clear = QAction("清除模拟", menu)
        act_clear.triggered.connect(pet.clear_agent_simulate)
        menu.addAction(act_clear)
        return menu
