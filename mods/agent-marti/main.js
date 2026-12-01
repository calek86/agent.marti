import { View, div, svg, image } from "gpui-kit";
import { h_flex, ScrollHandle } from "gpui-base";
import { spaces, panes, run, openOverlay, theme, window as herdrWindow, settings, props, home } from "herdr";

const clean = (value) =>
  (value ?? "").replace(/^[^\p{L}\p{N}\p{Ps}\p{Pi}]+/u, "").replace(/^\[ [!.] \] /, "").trim();

function label(tab, lead) {
  const program = lead?.program?.name;
  const base = tab.named ? tab.name : program ?? "Terminal";
  if (!lead?.program?.agent) return base;
  const live = clean(lead.title);
  const path = /^[~/]|^[A-Za-z]:\\/.test((lead.title ?? "").replace(/^[^\p{L}\p{N}~/]+/u, ""));
  const telling = live && live !== lead.terminal && live !== program && !path && !live.includes("@") && live.toLowerCase() !== lead.program.key;
  return (tab.name === program || !tab.named) && telling ? live : base;
}

function folder(cwd) {
  if (!cwd) return "";
  const h = home();
  return cwd === h ? "~" : cwd.startsWith(h + "/") ? "~" + cwd.slice(h.length) : cwd;
}

// Pane header for this layout's hover-revealed frames (one copy per pane).
// The shipped `pane` header only adds its buttons after its own hover event
// and runs them on a full click with the pane id from its last render. Over
// this layout's see-through panes the header is drawn on top of the terminal
// and hides when the pointer leaves, so the press also reached the terminal
// under it and the click was often lost, or landed with a stale pane. Here the
// buttons are always present while the frame shows the header, they act on
// the press and stop it there, and they read the pane id when pressed.
// Zoom is offered only when the tab has more than one pane: Herdr doesn't
// zoom a tab's only pane.
function paneButton(t, id, icon, tip, act) {
  return div()
    .id(id)
    .p(3)
    .rounded(4)
    .flex_none()
    .text_color(t.dim)
    .hover((s) => s.bg(t.hover).text_color(t.foreground))
    .tooltip(tip)
    .on_mouse_down("left", (_e, cx) => {
      cx.stop_propagation();
      act();
    })
    .on_mouse_up("left", (_e, cx) => cx.stop_propagation())
    .on_click((_e, cx) => cx.stop_propagation())
    .child(svg(`mods/pane/${icon}.svg`).size(14));
}

function paneHeader() {
  const t = theme();
  const all = panes();
  const p = all.find((item) => item.pane === props()?.pane);
  if (!p) return div();
  const target = () => props()?.pane ?? p.pane;
  const name = p.name || ((p.program?.agent || p.program?.shell) && p.program.name) || p.title || p.program?.name || "shell";
  const program = p.program;
  const pic = program?.icon
    ? (program.tint ? svg(program.icon).size(14).flex_none().text_color(t.dim) : image(program.icon).w(14).h(14).flex_none())
    : null;
  const split = all.filter((item) => item.tab === p.tab).length > 1;
  const st = p.status;
  return h_flex()
    .id(`am-head-${p.pane}`)
    .size_full()
    .px(10)
    .gap(8)
    .items_center()
    .bg(t.background)
    .border_b(1)
    .border_color(t.border)
    .text_size(12)
    .on_click(() => run("pane.focus", { pane: target() }))
    .when(Boolean(pic), (el) => el.child(pic))
    .child(div().flex_none().truncate().max_w(260).font_medium().text_color(t.foreground).child(name))
    .child(div().flex_1().truncate().text_color(t.dim).child(folder(p.cwd)))
    .when(st === "working", (el) => el.child(svg("mods/workspace-chrome/spinner.svg").size(12).flex_none().text_color(t.working).spin(900)))
    .when(st === "blocked", (el) => el.child(div().flex_none().px(6).h(18).flex().items_center().rounded(5).bg(t.blocked + "26").text_size(10.5).font_semibold().text_color(t.blocked).child("Needs you")))
    .when(st === "done", (el) => el.child(div().size(7).flex_none().rounded(4).bg(t.done)))
    .child(paneButton(t, `am-r-${p.pane}`, "split-right", "Split right", () => run("pane.split", { direction: "right", pane: target() })))
    .child(paneButton(t, `am-d-${p.pane}`, "split-down", "Split down", () => run("pane.split", { direction: "down", pane: target() })))
    .when(split || p.zoomed, (el) => el.child(paneButton(t, `am-z-${p.pane}`, p.zoomed ? "unzoom" : "zoom", p.zoomed ? "Restore" : "Maximize", () => run("pane.zoom", { pane: target() }))))
    .child(paneButton(t, `am-x-${p.pane}`, "close", "Close pane", () => run("pane.close", { pane: target() })));
}

export default class AgentMarti extends View {
  init() {
    this.pressed = null;
    this.scroll = ScrollHandle.new();
    this.swipe = { acc: 0, steps: 0, at: 0, last: 0 };
  }

  rename(tab, shown) {
    openOverlay({
      mod: "prompt",
      kind: "dialog",
      width: 440,
      height: 240,
      props: {
        title: "Rename tab",
        value: shown,
        hint: "This name stays. Clear it to let Herdr name the tab again.",
        command: { name: "tab.rename", args: { id: tab.id } },
      },
    });
  }

  wheel(event) {
    if (event.delta_lines) {
      if (event.delta_lines.y) run(event.delta_lines.y > 0 ? "tab.prev" : "tab.next");
      return;
    }
    const swipe = this.swipe;
    const now = Date.now();
    if (event.touch_phase === "started" || now - swipe.at > 250 || event.delta.y * swipe.acc < 0) {
      swipe.acc = 0;
      swipe.steps = 0;
    }
    swipe.at = now;
    swipe.acc += event.delta.y;
    const need = swipe.steps ? 60 : 20;
    if (Math.abs(swipe.acc) < need || now - swipe.last < 100) return;
    swipe.acc -= Math.sign(swipe.acc) * need;
    swipe.steps += 1;
    swipe.last = now;
    run(event.delta.y > 0 ? "tab.prev" : "tab.next");
  }

  render() {
    if (props()?.pane) return paneHeader();
    if ((props()?.role ?? "tabs") !== "tabs") return div();
    const colors = theme();
    const space = spaces().find((item) => item.active);
    const shown = space?.tabs ?? [];
    const active = shown.findIndex((tab) => tab.active);
    const selected = shown[active]?.id;
    if (selected !== this.selected || active !== this.selectedIndex) {
      this.selected = selected;
      this.selectedIndex = active;
      if (active >= 0) this.scroll.scroll_to_item(active);
    }
    const stop = (_event, cx) => cx.stop_propagation();
    const frame = herdrWindow();
    const lights = frame?.platform === "macos" && frame.titlebar === "none" && !frame.fullscreen
      ? Math.max(16, (18 + 64) / (settings().zoom || 1))
      : 12;
    const tab = (item, index) => {
      const lead = panes().find((pane) => pane.tab === item.id && pane.program?.agent)
        ?? panes().find((pane) => pane.tab === item.id);
      const program = lead?.program;
      const name = label(item, lead);
      const status = item.status === "working" || item.status === "blocked" || item.status === "done"
        ? item.status
        : "";
      return h_flex().id(`tab-${item.id}`).h(30).px(10).gap(7).rounded(8).items_center().flex_none()
        .text_size(13)
        .when(index <= active, (el) => el.on_size_change((_size, cx) => {
          this.scroll.scroll_to_item(active);
          cx.notify();
        }))
        .bg(item.active ? "#161b24a6" : "#00000000")
        .border(1)
        .border_color(item.active ? colors.accent : "#00000000")
        .text_color(item.active ? colors.foreground : colors.muted)
        .hover((style) => style.bg(item.active ? "#161b24a6" : colors.hover))
        .on_mouse_down("left", (event, cx) => {
          cx.stop_propagation();
          this.pressed = index;
          if (event.click_count === 2) this.rename(item, name);
        })
        .on_mouse_up("left", () => {
          const from = this.pressed;
          this.pressed = null;
          if (from !== null && from !== index) {
            run("tab.move", { id: shown[from].id, index: space.tabs.findIndex((entry) => entry.id === item.id) + 1 });
          } else {
            run("tab.select", { id: item.id });
          }
        })
        .on_mouse_down("right", (_event, cx) => {
          cx.stop_propagation();
          openOverlay({
            mod: "menu",
            kind: "popup",
            width: 200,
            props: { tab: "tab", target: { id: item.id, space: space.id } },
          });
        })
        .when(Boolean(program?.icon), (el) => el.child(
          program.tint ? svg(program.icon).size(14).text_color(colors.muted) : image(program.icon).size(14),
        ))
        .when(Boolean(status), (el) => el.child(div().size(7).rounded(4).flex_none().bg(colors[status])))
        .child(div().max_w(180).truncate().child(item.zoomed ? `${name}  zoom` : name))
        .when(item.active, (el) => el.child(
          div().id(`close-${item.id}`).px(2).text_color(colors.dim)
            .on_mouse_down("left", stop)
            .on_click((_event, cx) => {
              cx.stop_propagation();
              run("tab.close", { id: item.id });
            })
            .child("×"),
        ));
    };
    const plus = div().id("tab-new").size(28).flex_none().flex().items_center().justify_center()
      .rounded(8).text_size(18).text_color(colors.foreground)
      .hover((style) => style.bg(colors.hover))
      .on_mouse_down("left", stop)
      .on_click(() => openOverlay({ mod: "new-menu", kind: "popup", width: 250, height: 512 }))
      .child("+");
    return h_flex().size_full().min_w(0).pl(lights).pr(12).gap(6).items_center()
      .on_mouse_up("left", () => { this.pressed = null; })
      .on_scroll_wheel((event) => this.wheel(event))
      .child(h_flex().id("tab-scroll").flex_1().min_w(0).h_full().items_center().gap(4).overflow_x_scrollbar()
        .track_scroll(this.scroll)
        .on_size_change((_size, cx) => {
          if (active >= 0) {
            this.scroll.scroll_to_item(active);
            cx.notify();
          }
        })
        .children(shown.map(tab)))
      .child(plus);
  }
}
