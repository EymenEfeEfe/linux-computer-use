// Sends mouse and keyboard input to the compositor through its virtual input protocols. install.sh builds it.
//
//   input m X Y W H      pointer to X,Y on a layout of W x H
//   input p B / r B      press / release button B (1 left, 2 right, 3 middle)
//   input w DX DY        scroll by steps, down and right positive
//   input k ctrl+l       press a key with modifiers
//   input t TEXT         type TEXT, any language
//   input s MS           wait
//
// Several of these may follow each other in one call. As soon as the file $STOP_FILE exists it lets go of everything and exits with 3.
// Without arguments it says whether the compositor can be used (exit code 0). "input outputs" lists the monitors as X Y W H NAME.
#define _GNU_SOURCE
#include <linux/input-event-codes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon.h>

#include "kb.h"
#include "pt.h"
#include "xo.h"

// The plain keys. Characters a US keyboard does not have go on those the text does not need. (Not on F13 and up:
// F20 is the key that mutes the microphone.)
static const struct { const char *name; int code; } plain[] = {
    { "BKSL", 51 }, { "TLDE", 49 }, { "AB10", 61 }, { "AB09", 60 }, { "AB08", 59 }, { "AC11", 48 }, { "AC10", 47 }, { "AD12", 35 },
    { "AD11", 34 }, { "AE12", 21 }, { "AE11", 20 }, { "AE10", 19 }, { "AE09", 18 }, { "AE08", 17 }, { "AE07", 16 }, { "AE06", 15 },
    { "AE05", 14 }, { "AE04", 13 }, { "AE03", 12 }, { "AE02", 11 }, { "AE01", 10 }, { "AD01", 24 }, { "AD02", 25 }, { "AD03", 26 },
    { "AD04", 27 }, { "AD05", 28 }, { "AD06", 29 }, { "AD07", 30 }, { "AD08", 31 }, { "AD09", 32 }, { "AD10", 33 }, { "AC01", 38 },
    { "AC02", 39 }, { "AC03", 40 }, { "AC04", 41 }, { "AC05", 42 }, { "AC06", 43 }, { "AC07", 44 }, { "AC08", 45 }, { "AC09", 46 },
    { "AB01", 52 }, { "AB02", 53 }, { "AB03", 54 }, { "AB04", 55 }, { "AB05", 56 }, { "AB06", 57 }, { "AB07", 58 },
};
#define PLAIN ((int)(sizeof plain / sizeof *plain))

static struct wl_display *display;
static struct wl_seat *seat;
static struct zwlr_virtual_pointer_manager_v1 *pointers;
static struct zwp_virtual_keyboard_manager_v1 *keyboards;
static struct zwlr_virtual_pointer_v1 *pointer;
static struct zwp_virtual_keyboard_v1 *keyboard;
static struct xkb_context *context;
static struct xkb_keymap *keymap;
static uint32_t given[PLAIN]; // the character on plain[i], if it is not the usual one
static int down;      // the button that is held
static const char *stop_file;

static int stopped(void) { return stop_file && !access(stop_file, F_OK); }

static struct zxdg_output_manager_v1 *layout;
static struct monitor { struct wl_output *output; int x, y, w, h; char name[64]; } monitors[16];
static int monitor_count;

static void on_position(void *data, struct zxdg_output_v1 *o, int32_t x, int32_t y)
{
    (void)o;
    ((struct monitor *)data)->x = x, ((struct monitor *)data)->y = y;
}
static void on_size(void *data, struct zxdg_output_v1 *o, int32_t w, int32_t h)
{
    (void)o;
    ((struct monitor *)data)->w = w, ((struct monitor *)data)->h = h;
}
static void on_done(void *data, struct zxdg_output_v1 *o) { (void)data, (void)o; }
static void on_name(void *data, struct zxdg_output_v1 *o, const char *name)
{
    (void)o;
    snprintf(((struct monitor *)data)->name, sizeof monitors->name, "%s", name);
}
static void on_description(void *data, struct zxdg_output_v1 *o, const char *text) { (void)data, (void)o, (void)text; }

static void on_global(void *data, struct wl_registry *r, uint32_t name, const char *what, uint32_t version)
{
    (void)data;
    if (!strcmp(what, "zwlr_virtual_pointer_manager_v1"))
        pointers = wl_registry_bind(r, name, &zwlr_virtual_pointer_manager_v1_interface, 1);
    else if (!strcmp(what, "zwp_virtual_keyboard_manager_v1"))
        keyboards = wl_registry_bind(r, name, &zwp_virtual_keyboard_manager_v1_interface, 1);
    else if (!strcmp(what, "zxdg_output_manager_v1"))
        layout = wl_registry_bind(r, name, &zxdg_output_manager_v1_interface, version < 2 ? version : 2);
    else if (!strcmp(what, "wl_output") && monitor_count < 16)
        monitors[monitor_count++].output = wl_registry_bind(r, name, &wl_output_interface, 1);
    else if (!strcmp(what, "wl_seat") && !seat)
        seat = wl_registry_bind(r, name, &wl_seat_interface, 1);
}
static void on_gone(void *data, struct wl_registry *r, uint32_t name) { (void)data, (void)r, (void)name; }

static uint32_t now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

static void rest(int ms)
{
    wl_display_roundtrip(display);
    for (; ms > 0 && !stopped(); ms -= 20)
        usleep((ms < 20 ? ms : 20) * 1000);
    if (!stopped())
        return;
    // leave nothing pressed
    if (down) {
        zwlr_virtual_pointer_v1_button(pointer, now(), down, 0);
        zwlr_virtual_pointer_v1_frame(pointer);
    }
    for (int code = 1; keyboard && code < 200; code++)
        zwp_virtual_keyboard_v1_key(keyboard, now(), code, 0);
    if (keyboard)
        zwp_virtual_keyboard_v1_modifiers(keyboard, 0, 0, 0, 0);
    wl_display_roundtrip(display);
    exit(3);
}

static void fail(const char *why, const char *what)
{
    fprintf(stderr, "%s%s%s\n", why, what ? ": " : "", what ? what : "");
    exit(1);
}

// A US keyboard with the changes in `given`.
static void load_keymap(void)
{
    char text[8192];
    int n = snprintf(text, sizeof text,
        "xkb_keymap {\nxkb_keycodes { include \"evdev+aliases(qwerty)\" };\nxkb_types { include \"complete\" };\n"
        "xkb_compatibility { include \"complete\" };\nxkb_symbols {\ninclude \"pc+us+inet(evdev)\"\n");
    for (int i = 0; i < PLAIN; i++)
        if (given[i])
            n += snprintf(text + n, sizeof text - n, "replace key <%s> { type = \"ONE_LEVEL\", [ U%04X ] };\n", plain[i].name, given[i]);
    snprintf(text + n, sizeof text - n, "};\n};\n");

    if (keymap)
        xkb_keymap_unref(keymap);
    keymap = xkb_keymap_new_from_string(context, text, XKB_KEYMAP_FORMAT_TEXT_V1, 0);
    if (!keymap)
        fail("keymap", NULL);
    char *whole = xkb_keymap_get_as_string(keymap, XKB_KEYMAP_FORMAT_TEXT_V1);
    size_t size = strlen(whole) + 1;
    int fd = memfd_create("keymap", MFD_CLOEXEC);
    if (fd < 0 || write(fd, whole, size) != (ssize_t)size)
        fail("memfd", NULL);
    free(whole);
    if (keyboard)
        zwp_virtual_keyboard_v1_destroy(keyboard);
    keyboard = zwp_virtual_keyboard_manager_v1_create_virtual_keyboard(keyboards, seat);
    zwp_virtual_keyboard_v1_keymap(keyboard, WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1, fd, size);
    zwp_virtual_keyboard_v1_modifiers(keyboard, 0, 0, 0, 0);
    rest(80); // programs need a moment for a new keymap
    close(fd);
}

// Some letters have two names, as gbreve and U011F.
static int same(xkb_keysym_t a, xkb_keysym_t b)
{
    return a == b || (xkb_keysym_to_utf32(a) > 0x7f && xkb_keysym_to_utf32(a) == xkb_keysym_to_utf32(b));
}

static int is_plain(xkb_keycode_t code)
{
    for (int i = 0; i < PLAIN; i++)
        if (code == (xkb_keycode_t)plain[i].code)
            return 1;
    return code == KEY_SPACE + 8 || code == KEY_ENTER + 8 || code == KEY_TAB + 8;
}

// typing: not on a key like the one for the euro, which programs do not take text from
static xkb_keycode_t find(xkb_keysym_t want, int *shift, int typing)
{
    for (int level = 0; level < 2; level++)
        for (xkb_keycode_t code = xkb_keymap_min_keycode(keymap); code <= xkb_keymap_max_keycode(keymap); code++) {
            const xkb_keysym_t *syms;
            if ((!typing || is_plain(code)) && xkb_keymap_key_get_syms_by_level(keymap, code, 0, level, &syms) == 1 && same(syms[0], want)) {
                *shift = level;
                return code;
            }
        }
    return 0;
}

static const struct { const char *name; int bit, code; } modifiers[] = {
    { "shift", 1, KEY_LEFTSHIFT }, { "ctrl", 4, KEY_LEFTCTRL }, { "control", 4, KEY_LEFTCTRL },
    { "alt", 8, KEY_LEFTALT }, { "super", 64, KEY_LEFTMETA }, { "win", 64, KEY_LEFTMETA },
};

static void stroke(xkb_keycode_t code, int mods)
{
    int held = 0;
    for (size_t i = 0; i < sizeof modifiers / sizeof *modifiers; i++)
        if (mods & modifiers[i].bit && !(held & modifiers[i].bit)) {
            held |= modifiers[i].bit;
            zwp_virtual_keyboard_v1_key(keyboard, now(), modifiers[i].code, 1);
            zwp_virtual_keyboard_v1_modifiers(keyboard, held, 0, 0, 0);
        }
    zwp_virtual_keyboard_v1_key(keyboard, now(), code - 8, 1);
    rest(6);
    zwp_virtual_keyboard_v1_key(keyboard, now(), code - 8, 0);
    for (size_t i = 0; i < sizeof modifiers / sizeof *modifiers; i++)
        if (held & modifiers[i].bit) {
            held &= ~modifiers[i].bit;
            zwp_virtual_keyboard_v1_key(keyboard, now(), modifiers[i].code, 0);
            zwp_virtual_keyboard_v1_modifiers(keyboard, held, 0, 0, 0);
        }
    rest(4);
}

static void combination(char *text)
{
    static const char *const names[][2] = {
        { "enter", "Return" }, { "esc", "Escape" }, { "backspace", "BackSpace" }, { "del", "Delete" },
        { "pageup", "Prior" }, { "pagedown", "Next" }, { "space", "space" }, { "plus", "plus" }, { "minus", "minus" },
    };
    if (!keyboard)
        load_keymap();
    int mods = 0, shift = 0;
    char *save, *part = strtok_r(text, "+", &save), *key = NULL;
    for (; part; part = strtok_r(NULL, "+", &save)) {
        int bit = 0;
        for (size_t i = 0; i < sizeof modifiers / sizeof *modifiers; i++)
            if (!strcasecmp(part, modifiers[i].name))
                bit = modifiers[i].bit;
        if (bit)
            mods |= bit;
        else if (key)
            fail("two keys", part);
        else
            key = part;
    }
    if (!key)
        fail("no key", NULL);
    for (size_t i = 0; i < sizeof names / sizeof *names; i++)
        if (!strcasecmp(key, names[i][0]))
            key = (char *)names[i][1];
    xkb_keysym_t sym = xkb_keysym_from_name(key, 0);
    if (sym == XKB_KEY_NoSymbol)
        sym = xkb_keysym_from_name(key, XKB_KEYSYM_CASE_INSENSITIVE);
    xkb_keycode_t code = sym ? find(sym, &shift, 0) : 0;
    if (!code)
        fail("unknown key", key);
    stroke(code, mods | shift);
}

static uint32_t next_char(const char **s)
{
    const unsigned char *p = (const unsigned char *)*s;
    int more = *p >= 0xf0 ? 3 : *p >= 0xe0 ? 2 : *p >= 0xc0 ? 1 : 0;
    uint32_t c = more ? *p & (0x3f >> more) : *p;
    for (p++; more-- && (*p & 0xc0) == 0x80; p++)
        c = c << 6 | (*p & 0x3f);
    *s = (const char *)p;
    return c;
}

static xkb_keysym_t sym_of(uint32_t c)
{
    return c == '\n' ? XKB_KEY_Return : c == '\t' ? XKB_KEY_Tab : xkb_utf32_to_keysym(c);
}

static void type(const char *text)
{
    while (*text) {
        memset(given, 0, sizeof given);
        load_keymap();
        // as much of it as fits on one keyboard
        const char *end = text, *at = text;
        int needed[PLAIN] = { 0 }, taken = 0, extras = 0, shift;
        uint32_t extra[PLAIN];
        while (*at) {
            uint32_t c = next_char(&at);
            int known = 0, key = -1;
            xkb_keycode_t code = find(sym_of(c), &shift, 1);
            for (int i = 0; i < extras; i++)
                known |= extra[i] == c;
            for (int i = 0; i < PLAIN; i++)
                if (code == (xkb_keycode_t)plain[i].code)
                    key = i;
            if ((!code && !known) || (key >= 0 && !needed[key])) {
                if (taken == PLAIN)
                    break;
                taken++;
                if (code)
                    needed[key] = 1;
                else
                    extra[extras++] = c;
            }
            end = at;
        }
        for (int i = 0, k = 0; k < extras; i++)
            if (!needed[i])
                given[i] = extra[k++];
        if (extras)
            load_keymap();
        while (text < end) {
            xkb_keycode_t code = find(sym_of(next_char(&text)), &shift, 1);
            if (code)
                stroke(code, shift);
        }
    }
    memset(given, 0, sizeof given);
    load_keymap(); // for a shortcut that follows
}

static int number(char **args, int count, int i)
{
    char *end;
    if (i >= count)
        fail("missing number", NULL);
    long n = strtol(args[i], &end, 10);
    if (*end || end == args[i])
        fail("not a number", args[i]);
    return n;
}

static void list_outputs(void)
{
    static const struct zxdg_output_v1_listener listener = { on_position, on_size, on_done, on_name, on_description };
    if (!layout)
        fail("the compositor does not describe its monitors", NULL);
    for (int i = 0; i < monitor_count; i++)
        zxdg_output_v1_add_listener(zxdg_output_manager_v1_get_xdg_output(layout, monitors[i].output), &listener, &monitors[i]);
    wl_display_roundtrip(display);
    for (int i = 0; i < monitor_count; i++)
        printf("%d %d %d %d %s\n", monitors[i].x, monitors[i].y, monitors[i].w, monitors[i].h, *monitors[i].name ? monitors[i].name : "?");
}

int main(int count, char **args)
{
    static const struct wl_registry_listener listener = { on_global, on_gone };
    static const int buttons[] = { 0, BTN_LEFT, BTN_RIGHT, BTN_MIDDLE };
    display = wl_display_connect(NULL);
    if (!display)
        fail("no wayland", NULL);
    wl_registry_add_listener(wl_display_get_registry(display), &listener, NULL);
    wl_display_roundtrip(display);
    if (!pointers || !keyboards || !seat)
        fail("the compositor has no virtual input", NULL);
    if (count == 2 && !strcmp(args[1], "outputs")) {
        list_outputs();
        return 0;
    }
    context = xkb_context_new(0);
    stop_file = getenv("STOP_FILE");

    for (int i = 1; i < count; i++) {
        char what = args[i][0];
        if (strchr("mprw", what) && !pointer)
            pointer = zwlr_virtual_pointer_manager_v1_create_virtual_pointer(pointers, seat);
        if (what == 'm') {
            zwlr_virtual_pointer_v1_motion_absolute(pointer, now(), number(args, count, i + 1), number(args, count, i + 2),
                number(args, count, i + 3), number(args, count, i + 4));
            zwlr_virtual_pointer_v1_frame(pointer);
            i += 4;
        } else if (what == 'p' || what == 'r') {
            int b = number(args, count, ++i);
            if (b < 1 || b > 3)
                fail("button", args[i]);
            zwlr_virtual_pointer_v1_button(pointer, now(), buttons[b], what == 'p');
            zwlr_virtual_pointer_v1_frame(pointer);
            down = what == 'p' ? buttons[b] : 0;
        } else if (what == 'w') {
            int steps[2] = { number(args, count, i + 2), number(args, count, i + 1) }; // vertical is axis 0
            for (int axis = 0; axis < 2; axis++)
                for (int k = 0; k < abs(steps[axis]); k++) {
                    int way = steps[axis] > 0 ? 1 : -1;
                    zwlr_virtual_pointer_v1_axis_source(pointer, WL_POINTER_AXIS_SOURCE_WHEEL);
                    zwlr_virtual_pointer_v1_axis_discrete(pointer, now(), axis, wl_fixed_from_int(15 * way), way);
                    zwlr_virtual_pointer_v1_frame(pointer);
                    rest(12);
                }
            i += 2;
        } else if (what == 's') {
            rest(number(args, count, ++i));
        } else if ((what == 'k' || what == 't') && i + 1 < count) {
            i++;
            if (what == 'k')
                combination(args[i]);
            else
                type(args[i]);
        } else {
            fail("what is", args[i]);
        }
        wl_display_roundtrip(display);
    }
    rest(40);
    return 0;
}
