(function () {
  function wireConfirmDialogs() {
    document.querySelectorAll('form[data-confirm]').forEach(function (form) {
      form.addEventListener('submit', function (event) {
        if (!confirm(form.getAttribute('data-confirm'))) {
          event.preventDefault();
        }
      });
    });
  }

  function wireMobileMenu() {
    var openButton = document.getElementById('menu-toggle');
    var closeButton = document.getElementById('mobile-menu-close');
    var panel = document.getElementById('mobile-menu-panel');
    var overlay = document.getElementById('mobile-menu-overlay');
    if (!openButton || !closeButton || !panel || !overlay) return;
    var pageRegions = document.querySelectorAll('body > div > header, body > div > main, body > div > footer');

    function setMenuState(isOpen) {
      var wasOpen = !panel.inert;
      panel.inert = !isOpen;
      pageRegions.forEach(function (region) { region.inert = isOpen; });
      panel.classList.toggle('translate-x-full', !isOpen);
      overlay.classList.toggle('opacity-0', !isOpen);
      overlay.classList.toggle('pointer-events-none', !isOpen);
      document.body.classList.toggle('overflow-hidden', isOpen);
      openButton.setAttribute('aria-expanded', String(isOpen));
      if (isOpen) {
        closeButton.focus();
      } else if (wasOpen && openButton.getClientRects().length) {
        openButton.focus();
      }
    }

    setMenuState(false);

    openButton.addEventListener('click', function () {
      setMenuState(panel.inert);
    });

    closeButton.addEventListener('click', function () {
      setMenuState(false);
    });

    overlay.addEventListener('click', function () {
      setMenuState(false);
    });

    panel.querySelectorAll('a').forEach(function (link) {
      link.addEventListener('click', function () {
        setMenuState(false);
      });
    });

    document.addEventListener('keydown', function (event) {
      if (panel.inert) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        setMenuState(false);
      }
      if (event.key === 'Tab') {
        var controls = Array.from(panel.querySelectorAll('a[href], button:not([disabled]), summary'))
          .filter(function (control) { return control.getClientRects().length; });
        var first = controls[0];
        var last = controls[controls.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    });

    window.matchMedia('(min-width: 900px)').addEventListener('change', function (event) {
      if (event.matches && !panel.inert) {
        setMenuState(false);
        document.querySelector('.site-brand').focus();
      }
    });
  }

  function wireDesktopNavigation() {
    var nav = document.getElementById('site-nav-desktop');
    if (!nav) return;
    var groups = nav.querySelectorAll('details');

    function closeGroups(except) {
      groups.forEach(function (group) {
        if (group !== except) group.open = false;
      });
    }

    groups.forEach(function (group) {
      group.addEventListener('toggle', function () {
        if (group.open) closeGroups(group);
      });
    });

    document.addEventListener('click', function (event) {
      if (!nav.contains(event.target)) closeGroups();
    });
    document.addEventListener('focusin', function (event) {
      closeGroups(event.target.closest('#site-nav-desktop details'));
    });
    nav.addEventListener('keydown', function (event) {
      var group = nav.querySelector('details[open]');
      if (event.key === 'Escape' && group) {
        group.open = false;
        group.querySelector('summary').focus();
      }
    });
  }

  function ensureButtonTypes() {
    document.querySelectorAll('form button:not([type])').forEach(function (button) {
      button.setAttribute('type', 'submit');
    });
  }

  function bindLabelsToInputs() {
    var autoIndex = 0;
    document.querySelectorAll('form div').forEach(function (container) {
      var label = container.querySelector(':scope > label');
      if (!label || label.hasAttribute('for')) return;
      var control = container.querySelector(':scope > input, :scope > select, :scope > textarea');
      if (!control) return;
      if (!control.id) {
        autoIndex += 1;
        control.id = 'field-auto-' + autoIndex;
      }
      label.setAttribute('for', control.id);
    });
  }

  function wireFormLoadingStates() {
    document.querySelectorAll('form').forEach(function (form) {
      if (!form.method || form.method.toLowerCase() !== 'post') return;
      if (form.getAttribute('data-loading') === 'off') return;

      form.addEventListener('submit', function (event) {
        if (event.defaultPrevented) return;
        if (form.dataset.submitting === '1') {
          event.preventDefault();
          return;
        }
        form.dataset.submitting = '1';

        form.querySelectorAll('button[type="submit"], input[type="submit"]').forEach(function (submitControl) {
          if (submitControl.disabled) return;
          submitControl.disabled = true;
          submitControl.classList.add('opacity-70', 'cursor-not-allowed');

          var loadingText = submitControl.getAttribute('data-loading-text') || 'Processando...';
          if (submitControl.tagName === 'BUTTON') {
            var label = submitControl.querySelector('span') || submitControl;
            submitControl.dataset.originalText = label.textContent;
            label.textContent = loadingText;
          } else if (submitControl.tagName === 'INPUT') {
            submitControl.dataset.originalValue = submitControl.value;
            submitControl.value = loadingText;
          }
        });
      });
    });
    window.addEventListener('pageshow', function (event) {
      if (!event.persisted) return;
      document.querySelectorAll('form[data-submitting="1"]').forEach(function (form) {
        delete form.dataset.submitting;
        form.querySelectorAll('[data-original-text], [data-original-value]').forEach(function (control) {
          control.disabled = false;
          control.classList.remove('opacity-70', 'cursor-not-allowed');
          if (control.tagName === 'BUTTON') {
            var label = control.querySelector('span') || control;
            label.textContent = control.dataset.originalText;
            delete control.dataset.originalText;
          } else {
            control.value = control.dataset.originalValue;
            delete control.dataset.originalValue;
          }
        });
      });
    });
  }

  function wireExportLinkLoading() {
    document.querySelectorAll('a[data-loading-link], a[href*="/export/"]').forEach(function (link) {
      var label = link.querySelector('[data-action-label]');
      if (!label) return;
      link.addEventListener('click', function (event) {
        if (link.dataset.busy === '1') {
          event.preventDefault();
          return;
        }
        link.dataset.busy = '1';
        link.classList.add('opacity-70', 'pointer-events-none');

        var loadingText = link.getAttribute('data-loading-text') || 'Gerando...';
        var originalText = label.textContent;
        label.textContent = loadingText;
        window.setTimeout(function () {
          delete link.dataset.busy;
          link.classList.remove('opacity-70', 'pointer-events-none');
          label.textContent = originalText;
        }, 1500);
      });
    });
  }

  function wireThemeSwitches() {
    var forms = document.querySelectorAll('[data-theme-form]');
    var feedback = document.getElementById('theme-feedback');
    var saving = false;

    forms.forEach(function (form) {
      form.addEventListener('submit', async function (event) {
        event.preventDefault();
        if (saving) return;
        saving = true;
        feedback.textContent = '';
        var theme = form.elements.theme.value;
        try {
          var response = await fetch(form.action, {
            method: 'POST',
            body: new URLSearchParams(new FormData(form)),
            headers: { Accept: 'application/json' },
            redirect: 'error'
          });
          if (!response.ok || (await response.json()).theme !== theme) throw new Error();
          var dark = theme === 'dark';
          document.documentElement.dataset.theme = theme;
          forms.forEach(function (switchForm) {
            switchForm.elements.theme.value = dark ? 'light' : 'dark';
            switchForm.querySelector('[role="switch"]').setAttribute('aria-checked', String(dark));
          });
          var accountTheme = document.getElementById('account-theme');
          if (accountTheme) accountTheme.value = theme;
        } catch {
          feedback.textContent = 'Não foi possível salvar o tema. Tente novamente.';
        } finally {
          saving = false;
        }
      });
    });
  }

  function wireAuthorAvatarFallback() {
    document.querySelectorAll('[data-author-avatar-image]').forEach(function (image) {
      var fallback = image.parentElement && image.parentElement.querySelector('[data-author-avatar-fallback]');
      if (!fallback) return;

      var revealFallback = function () {
        image.classList.add('hidden');
        fallback.classList.remove('hidden');
        fallback.classList.add('flex');
      };

      image.addEventListener('error', revealFallback);

      if (image.complete && image.naturalWidth === 0) {
        revealFallback();
      }
    });
  }

  function showFieldFeedback(feedback, text, state) {
    feedback.textContent = text;
    feedback.dataset.state = state;
  }

  function wireRegistrationAvailability() {
    var form = document.querySelector('[data-registration-check]');
    if (!form) return;
    var messages = {
      email: {
        invalid: 'Informe um e-mail válido.',
        available: 'E-mail disponível.',
        in_use: 'E-mail em uso.'
      },
      username: {
        invalid: 'Use de 3 a 40 letras, números, pontos, hífens ou sublinhados. Comece com uma letra ou número.',
        available: 'Nome de usuário disponível.',
        in_use: 'Nome de usuário em uso.'
      }
    };
    Object.keys(messages).forEach(function (field) {
      var input = form.elements[field];
      var feedback = document.getElementById(field + '-feedback');
      var timer;
      var pending;
      function check() {
        window.clearTimeout(timer);
        if (pending) pending.abort();
        var value = input.value.trim();
        showFieldFeedback(feedback, '', '');
        if (!value) return;
        var valid = field === 'email' ? input.validity.valid : /^[a-z0-9][a-z0-9._-]{2,39}$/i.test(value);
        if (!valid) {
          showFieldFeedback(feedback, messages[field].invalid, 'error');
          return;
        }
        timer = window.setTimeout(async function () {
          var controller = new AbortController();
          pending = controller;
          try {
            var body = new URLSearchParams({field: field, value: value});
            var response = await fetch(form.dataset.registrationCheck, {
              method: 'POST',
              body: body,
              signal: controller.signal,
              headers: {'X-CSRF-Token': form.elements._csrf_token.value}
            });
            if (!response.ok) throw new Error();
            var status = (await response.json()).status;
            if (!controller.signal.aborted) {
              showFieldFeedback(feedback, messages[field][status], status === 'available' ? 'success' : 'error');
            }
          } catch {
            if (!controller.signal.aborted) {
              showFieldFeedback(feedback, 'Consulta indisponível. O cadastro verificará este campo ao enviar.', '');
            }
          }
        }, 450);
      }
      input.addEventListener('input', check);
      if (input.value) check();
    });
  }

  function wirePasswordConfirmation() {
    document.querySelectorAll('[data-password-match]').forEach(function (form) {
      var password = form.elements.password;
      var confirmation = form.elements.password_confirmation;
      var feedback = document.getElementById('password_confirmation-feedback');
      function compare() {
        var filled = Boolean(password.value && confirmation.value);
        var matches = password.value === confirmation.value;
        confirmation.setCustomValidity(filled && !matches ? 'As senhas não conferem.' : '');
        showFieldFeedback(
          feedback,
          filled ? (matches ? 'As senhas conferem.' : 'As senhas não conferem.') : '',
          filled ? (matches ? 'success' : 'error') : ''
        );
      }
      password.addEventListener('input', compare);
      confirmation.addEventListener('input', compare);
      compare();
    });
  }

  function wireDismissibleNotices() {
    document.querySelectorAll('[data-dismiss-notice]').forEach(function (notice) {
      var button = notice.querySelector('button');
      var timer;
      function close() {
        window.clearTimeout(timer);
        if (notice.contains(document.activeElement)) document.getElementById('main-content').focus();
        var stack = notice.parentElement;
        notice.remove();
        if (!stack.childElementCount) stack.remove();
      }
      function schedule() {
        window.clearTimeout(timer);
        if (!notice.matches(':hover') && !notice.contains(document.activeElement)) {
          timer = window.setTimeout(close, 8000);
        }
      }
      button.hidden = false;
      button.addEventListener('click', close);
      notice.addEventListener('mouseenter', function () { window.clearTimeout(timer); });
      notice.addEventListener('mouseleave', schedule);
      notice.addEventListener('focusin', function () { window.clearTimeout(timer); });
      notice.addEventListener('focusout', function () { window.setTimeout(schedule, 0); });
      schedule();
    });
  }

  function wireRecoveryCopy() {
    var button = document.querySelector('[data-copy-recovery]');
    if (!button) return;
    var code = document.getElementById('recovery-code');
    var feedback = document.getElementById('copy-status');
    var glyph = button.querySelector('use');
    var label = button.querySelector('span');
    var timer;
    button.addEventListener('click', async function () {
      window.clearTimeout(timer);
      var copied = false;
      try {
        await navigator.clipboard.writeText(code.textContent.trim());
        copied = true;
      } catch {
        var selection = window.getSelection();
        var range = document.createRange();
        range.selectNodeContents(code);
        selection.removeAllRanges();
        selection.addRange(range);
        try { copied = document.execCommand('copy'); } catch { copied = false; }
        if (copied) selection.removeAllRanges();
      }
      glyph.setAttribute('href', copied ? '#if-check' : '#if-copy');
      label.textContent = copied ? 'Copiado!' : 'Copiar código';
      feedback.textContent = copied ? 'Código copiado.' : 'Código selecionado. Use o atalho de copiar.';
      feedback.classList.toggle('sr-only', copied);
      timer = window.setTimeout(function () {
        glyph.setAttribute('href', '#if-copy');
        label.textContent = 'Copiar código';
        feedback.textContent = '';
        feedback.classList.add('sr-only');
      }, 3000);
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    ensureButtonTypes();
    wireConfirmDialogs();
    wireFormLoadingStates();
    wireExportLinkLoading();
    wireAuthorAvatarFallback();
    wireMobileMenu();
    wireDesktopNavigation();
    wireThemeSwitches();
    wireRegistrationAvailability();
    wirePasswordConfirmation();
    wireDismissibleNotices();
    wireRecoveryCopy();
    bindLabelsToInputs();
  });
})();
