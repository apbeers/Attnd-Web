// Cards that work: one binding for every component's buttons and forms, used by Ask Attnd's chat (agent.js: working
// cards and the canvas) and by the MCP App cards Claude draws (mcp_server/templates/mcp_server/event_overview_app.html,
// inlined there). No per-component wiring: a component that draws
//   * a button [data-component-act="<action>"] (data-component-fields = its own values): an always-ask action;
//   * a form[data-component-form data-confirm-action="<action>"]: a form whose submit always asks;
//   * a form[data-component-form] (action = its view): everything else;
// works wherever it is shown, and a link the server marked [data-card-open] (a page a component draws:
// console.components mark_links) opens that component's card in place, with Back (`stack`). The server decides
// what a click means (agent/card_actions.py): it loads the component again as the person and runs only what it
// offers, always-ask actions only after the person confirms; an opened card is loaded as the person too.
// docs/web/ask-attnd-chat.md → Working cards, docs/web/mcp.md → Cards that work.
(function () {
  'use strict';

  // A form's values as {name: value or [values]} (files are left out: attach them in the console).
  function fieldsOf(form, submitter) {
    const out = {};
    if (!form) return out;
    let data;
    try { data = new FormData(form, submitter || undefined); } catch (err) { data = new FormData(form); }  // Not logged: an old browser without the submitter argument
    data.forEach((value, name) => {
      if (name === 'csrfmiddlewaretoken' || typeof value !== 'string') return;
      if (name in out) out[name] = [].concat(out[name], value);
      else out[name] = value;
    });
    return out;
  }

  // In-card navigation (one push / back stack for the chat and the MCP App): `nodes` (the opened card(s)) take the
  // card's place inside a frame that stays the card it came from: a bar with ← Back, and the opened card as a nested
  // panel under it (.card-stack in console.css). The item's name shows once: an opened card with its own header (a
  // working card: "Editing Food Truck Alley" and the Editing pill) names it there and the bar holds only ← Back;
  // any other opened card gets the name in the bar. Either way the frame is a region labelled by that name. A card
  // opened from an opened card is one more level in the same frame; Back goes back one level, and from the first puts
  // the card back as it was. The panel slides in on open and back on Back (none with prefers-reduced-motion:
  // motion.css). opts: {title: the item's name, from: the link tapped (focus returns to it)}.
  function motion(el, kind) {
    if (!el) return;
    el.dataset.cardMotion = kind;
    el.addEventListener('animationend', () => { delete el.dataset.cardMotion; }, { once: true });
  }
  // The heading an opened card names itself with (a working card's title), or null.
  function ownHeading(nodes) {
    return nodes.map((n) => n.querySelector && (n.matches('[data-working-card]') ? n : n.querySelector('[data-working-card]')))
      .filter(Boolean).map((w) => w.querySelector('.working-card__title[id]')).find(Boolean) || null;
  }
  function nameOf(nodes, opts) {
    const working = nodes.map((n) => n.querySelector && n.querySelector('[data-working-name]')).find(Boolean);
    const link = opts.from;
    return opts.title || (working && working.dataset.workingName)
      || (link && (link.textContent.trim() || link.getAttribute('aria-label'))) || '';
  }
  // What names the panel's card now: its own heading (the bar's title hidden) or the bar's title; the region is
  // labelled by it.
  function label(view, nodes, title) {
    const heading = ownHeading(nodes);
    const name = view.attndTitle;
    name.textContent = heading ? '' : title;
    name.hidden = !!heading;
    view.setAttribute('aria-labelledby', heading ? heading.id : name.id);
  }
  function stack(card, nodes, opts) {
    opts = opts || {};
    const title = nameOf(nodes, opts);
    const open = card.parentElement && card.parentElement.closest('[data-card-stack]');
    if (open && open.attndLevels) {  // one level deeper in the same frame
      const panel = open.querySelector('[data-card-panel]');
      open.attndLevels.push({ nodes: Array.from(panel.childNodes), title: open.attndLevelTitle, from: opts.from });
      panel.replaceChildren(...nodes);
      open.attndLevelTitle = title;
      label(open, nodes, title);
      motion(panel, 'push');
      open.querySelector('[data-card-back]').focus({ preventScroll: true });
      return open;
    }
    const view = document.createElement('section');
    view.className = 'card-stack';
    view.dataset.cardStack = '';
    const bar = document.createElement('div');
    bar.className = 'card-stack__bar';
    const back = document.createElement('button');
    back.type = 'button';
    back.className = 'card-stack__back';
    back.dataset.cardBack = '';
    const arrow = document.createElement('span');
    arrow.className = 'card-stack__arrow';
    arrow.setAttribute('aria-hidden', 'true');
    arrow.textContent = '←';
    back.append(arrow, 'Back');
    const name = document.createElement('h3');
    name.className = 'card-stack__title';
    name.id = `card-stack-${Math.random().toString(36).slice(2, 9)}`;
    bar.append(back, name);
    const panel = document.createElement('div');
    panel.className = 'card-stack__panel';
    panel.dataset.cardPanel = '';
    panel.append(...nodes);
    view.append(bar, panel);
    view.setAttribute('role', 'region');
    view.attndTitle = name;
    view.attndLevelTitle = title;
    label(view, nodes, title);
    card.replaceWith(view);
    view.attndBelow = card;
    view.attndFrom = opts.from || null;
    view.attndLevels = [];
    motion(panel, 'push');
    back.focus({ preventScroll: true });
    return view;
  }
  // Back from a stack: one level up, or the card it came from. Returns what is shown now.
  function unstack(view) {
    const level = view.attndLevels && view.attndLevels.pop();
    if (level) {
      const panel = view.querySelector('[data-card-panel]');
      panel.replaceChildren(...level.nodes);
      view.attndLevelTitle = level.title;
      label(view, level.nodes, level.title);
      motion(panel, 'back');
      if (level.from && panel.contains(level.from)) level.from.focus({ preventScroll: true });
      return view;
    }
    const card = view.attndBelow;
    view.replaceWith(card);
    motion(card, 'back');
    if (view.attndFrom && card.contains(view.attndFrom)) view.attndFrom.focus({ preventScroll: true });
    return card;
  }

  // What a click or a submit inside `scope` means, handed to `opts.run(request)`:
  //   {kind: 'act', card, action, params (JSON text or ''), form (a gated form, or null), submitter}
  //   {kind: 'form', card, form, submitter, url}
  //   {kind: 'open', card, component, ids, url, link}: a marked link (a new tab or window still opens the page)
  // `opts.card(el)` returns the card the element belongs to (null: not ours, the browser does what it does).
  // Back (`stack`) goes back one level (or puts the card back) and calls `opts.back(shown)` when given.
  function bind(scope, opts) {
    scope.addEventListener('click', (e) => {
      const back = e.target.closest && e.target.closest('[data-card-back]');
      const view = back && back.closest('[data-card-stack]');
      if (view && scope.contains(view) && view.attndBelow) {
        e.preventDefault();
        const shown = unstack(view);
        if (opts.back) opts.back(shown);
        return;
      }
      const link = e.target.closest && e.target.closest('a[data-card-open]');
      if (link && scope.contains(link) && !(e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button)) {
        const card = opts.card(link);
        if (!card) return;
        let ids = {};
        try { ids = JSON.parse(link.dataset.cardIds || '{}'); } catch (err) { return; }  // Not logged: a malformed link stays a link
        e.preventDefault();
        opts.run({ kind: 'open', card, component: link.dataset.cardOpen, ids, url: link.href, link });
        return;
      }
      const button = e.target.closest && e.target.closest('[data-component-act]');
      if (!button || !scope.contains(button) || button.disabled) return;
      const card = opts.card(button);
      if (!card) return;
      e.preventDefault();
      opts.run({ kind: 'act', card, action: button.dataset.componentAct, params: button.dataset.componentFields || '',
                 form: null, submitter: button });
    });
    scope.addEventListener('submit', (e) => {
      const form = e.target.closest && e.target.closest('form[data-component-form]');
      const card = form && opts.card(form);
      if (!card) return;
      e.preventDefault();
      if (form.dataset.confirmAction) {
        opts.run({ kind: 'act', card, action: form.dataset.confirmAction, params: '', form, submitter: e.submitter || null });
      } else {
        opts.run({ kind: 'form', card, form, submitter: e.submitter || null, url: form.getAttribute('action') || '' });
      }
    });
  }

  window.attndCardActions = { bind, fieldsOf, stack };
})();
