// Cards that work: one binding for every component's buttons and forms, used by Ask Attnd's chat (agent.js: working
// cards and the canvas) and by the MCP App cards Claude draws (mcp_server/templates/mcp_server/event_overview_app.html,
// inlined there). No per-component wiring: a component that draws
//   * a button [data-component-act="<action>"] (data-component-fields = its own values): an always-ask action;
//   * a form[data-component-form data-confirm-action="<action>"]: a form whose submit always asks;
//   * a form[data-component-form] (action = its view): everything else;
// works wherever it is shown. The server decides what a click means (agent/card_actions.py): it loads the component
// again as the person and runs only what it offers, always-ask actions only after the person confirms.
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

  // What a click or a submit inside `scope` means, handed to `opts.run(request)`:
  //   {kind: 'act', card, action, params (JSON text or ''), form (a gated form, or null), submitter}
  //   {kind: 'form', card, form, submitter, url}
  // `opts.card(el)` returns the card the element belongs to (null: not ours, the browser does what it does).
  function bind(scope, opts) {
    scope.addEventListener('click', (e) => {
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

  window.attndCardActions = { bind, fieldsOf };
})();
