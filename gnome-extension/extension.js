// Answers two questions on the session bus: which windows are there, and please go to this one.
import Gio from 'gi://Gio';
import Shell from 'gi://Shell';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

const INTERFACE = `<node><interface name="org.linux_computer_use">
    <method name="Look"><arg type="s" direction="out"/></method>
    <method name="Focus"><arg type="u" direction="in"/><arg type="b" direction="out"/></method>
</interface></node>`;

export default class WindowsForComputerUse extends Extension {
    enable() {
        this._object = Gio.DBusExportedObject.wrapJSObject(INTERFACE, this);
        this._object.export(Gio.DBus.session, '/org/linux_computer_use');
    }

    disable() {
        this._object.unexport();
        this._object = null;
    }

    // From the bottom to the top.
    Look() {
        const [x, y] = global.get_pointer();
        const tracker = Shell.WindowTracker.get_default();
        const windows = global.get_window_actors().map(a => a.meta_window).filter(w => w && !w.is_override_redirect()).map(w => {
            const box = w.get_frame_rect(), workspace = w.get_workspace();
            return {
                id: w.get_id(),
                names: [w.get_wm_class(), w.get_wm_class_instance(), w.get_gtk_application_id(), w.get_sandboxed_app_id(), tracker.get_window_app(w)?.get_id().replace(/\.desktop$/, '')],
                title: w.get_title(),
                place: w.is_on_all_workspaces() || !workspace ? 'all workspaces' : `workspace ${workspace.index() + 1}`,
                box: [box.x, box.y, box.width, box.height],
                visible: !w.minimized && w.showing_on_its_workspace() && (w.is_on_all_workspaces() || !!workspace?.active),
                active: w.has_focus(),
            };
        });
        // The shell draws password dialogs, the run dialog and the overview itself: they are no windows.
        const modal = Main.actionMode !== Shell.ActionMode.NORMAL;
        return JSON.stringify({windows, modal, cursor: [x, y]});
    }

    Focus(id) {
        const window = global.get_window_actors().map(a => a.meta_window).find(w => w?.get_id() === id);
        if (window)
            Main.activateWindow(window);
        return !!window;
    }
}
