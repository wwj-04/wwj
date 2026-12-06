const dialogSelector = '[role="dialog"], .space-profile-modal';
const focusableSelector = [
  'a[href]',
  'button:not([disabled])',
  'input:not([disabled]):not([type="hidden"])',
  'select:not([disabled])',
  'textarea:not([disabled])',
  '[tabindex]:not([tabindex="-1"])',
].join(',');

let activeDialog = null;
let focusBeforeDialog = null;
let frame = 0;

const isVisible = (node) => {
  if (!(node instanceof HTMLElement) || node.hidden) return false;
  const style = window.getComputedStyle(node);
  return style.display !== 'none' && style.visibility !== 'hidden' && node.getClientRects().length > 0;
};

const visibleFocusableElements = (dialog) => (
  [...dialog.querySelectorAll(focusableSelector)].filter(isVisible)
);

const ensureDialogName = (dialog) => {
  dialog.setAttribute('role', 'dialog');
  dialog.setAttribute('aria-modal', 'true');
  dialog.tabIndex ||= -1;

  if (!dialog.hasAttribute('aria-label') && !dialog.hasAttribute('aria-labelledby')) {
    const heading = dialog.querySelector('h1, h2, h3');
    if (heading) {
      heading.id ||= `dialog-title-${Math.random().toString(36).slice(2, 9)}`;
      dialog.setAttribute('aria-labelledby', heading.id);
    } else {
      dialog.setAttribute('aria-label', '对话框');
    }
  }

  dialog.querySelectorAll('button').forEach((button) => {
    const text = (button.textContent || '').trim();
    if (!button.hasAttribute('aria-label') && ['×', '✕', '✖'].includes(text)) {
      button.setAttribute('aria-label', '关闭');
    }
  });
};

const enhanceAuthFeedback = () => {
  document.querySelectorAll('.auth-card > small').forEach((message, index) => {
    message.id ||= `auth-feedback-${index + 1}`;
    message.setAttribute('role', 'alert');
    message.setAttribute('aria-live', 'polite');
  });
};

const syncActiveDialog = () => {
  cancelAnimationFrame(frame);
  frame = requestAnimationFrame(() => {
    enhanceAuthFeedback();
    const dialogs = [...document.querySelectorAll(dialogSelector)].filter(isVisible);
    const nextDialog = dialogs.at(-1) || null;

    if (nextDialog) ensureDialogName(nextDialog);
    if (nextDialog === activeDialog) return;

    if (nextDialog) {
      focusBeforeDialog = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      activeDialog = nextDialog;
      const heading = activeDialog.querySelector('h1, h2, h3');
      if (heading instanceof HTMLElement) {
        heading.tabIndex = -1;
        heading.focus({ preventScroll: true });
      } else {
        visibleFocusableElements(activeDialog)[0]?.focus({ preventScroll: true });
      }
      return;
    }

    activeDialog = null;
    if (focusBeforeDialog?.isConnected) focusBeforeDialog.focus({ preventScroll: true });
    focusBeforeDialog = null;
  });
};

document.addEventListener('keydown', (event) => {
  if (!activeDialog || !isVisible(activeDialog)) return;

  if (event.key === 'Escape') {
    const closeButton = activeDialog.querySelector(
      'button[aria-label="关闭"], .quiz-close, .modal-close, .close-button',
    );
    if (closeButton instanceof HTMLElement) {
      event.preventDefault();
      closeButton.click();
    }
    return;
  }

  if (event.key !== 'Tab') return;
  const focusable = visibleFocusableElements(activeDialog);
  if (!focusable.length) {
    event.preventDefault();
    activeDialog.focus({ preventScroll: true });
    return;
  }

  const first = focusable[0];
  const last = focusable.at(-1);
  const activeIsFocusable = focusable.includes(document.activeElement);
  if (!activeIsFocusable) {
    event.preventDefault();
    (event.shiftKey ? last : first).focus();
  } else if (event.shiftKey && document.activeElement === first) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault();
    first.focus();
  }
}, true);

new MutationObserver(syncActiveDialog).observe(document.body, { childList: true, subtree: true });
syncActiveDialog();
