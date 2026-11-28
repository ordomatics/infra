/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { user } from "@web/core/user";

class RuntimeControlSystray extends Component {
    static props = [];
    static template = "runtime_control.Systray";

    setup() {
        this.state = useState({ allowed: false });
        onWillStart(async () => {
            this.state.allowed = await user.hasGroup("runtime_control.group_runtime_control");
        });
    }

    openRuntime() {
        window.location.assign("/runtime_control");
    }
}

registry.category("systray").add("runtime_control.systray", {
    Component: RuntimeControlSystray,
}, { sequence: 90 });
