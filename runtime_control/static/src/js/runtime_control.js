/** @odoo-module **/

import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { rpc } from "@web/core/network/rpc";
import { user } from "@web/core/user";

// Seconds left at which the clock changes colour, most urgent first.
const LEVELS = [
    [10 * 60, "red"],
    [30 * 60, "orange"],
    [60 * 60, "yellow"],
];

class RuntimeControlSystray extends Component {
    static props = [];
    static template = "runtime_control.Systray";

    setup() {
        this.state = useState({ allowed: false, remainingSeconds: null });
        this.refreshTimer = null;
        onWillStart(async () => {
            this.state.allowed = await user.hasGroup("runtime_control.group_runtime_control");
            if (this.state.allowed) {
                await this.refreshBalance();
                this.refreshTimer = window.setInterval(() => this.refreshBalance(), 60000);
            }
        });
        onWillUnmount(() => window.clearInterval(this.refreshTimer));
    }

    async refreshBalance() {
        try {
            const result = await rpc("/runtime_control/status", {});
            this.state.remainingSeconds = result.remaining_seconds;
        } catch {
            this.state.remainingSeconds = null;
        }
    }

    get urgency() {
        const seconds = this.state.remainingSeconds;
        if (seconds === null || seconds === undefined) return "";
        const level = LEVELS.find(([limit]) => seconds <= limit);
        return level ? level[1] : "";
    }

    get title() {
        return this.urgency
            ? `${this.balanceLabel} left before this site goes to sleep. Top up to keep it awake.`
            : "Runtime control";
    }

    get balanceLabel() {
        const seconds = this.state.remainingSeconds;
        if (seconds === null || seconds === undefined) return "—";
        const days = Math.floor(seconds / 86400);
        const hours = Math.floor((seconds % 86400) / 3600);
        const minutes = Math.floor((seconds % 3600) / 60);
        return `${days}d ${hours}h ${minutes}m`;
    }

    openRuntime() {
        window.location.assign("/runtime_control");
    }
}

registry.category("systray").add("runtime_control.systray", {
    Component: RuntimeControlSystray,
}, { sequence: 90 });
