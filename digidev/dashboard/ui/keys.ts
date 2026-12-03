// digidev dashboard — L1 shell: the single-key map (design-spec section 9).
// Single keys, no chords; ignored while typing and with meta/ctrl/alt held.
// Shift is not a modifier: T and ? need it. Esc closes popovers (native) or
// leaves a search field (blur). Page leaves register their own actions on
// the dispatcher the shell exposes as window.digidevKeys. There are no
// page-switch keys until a page target actually exists (D3).
//
// This module is unit-tested directly and inlined into shell.html's
// shell-body script by the L1 build (pinned by shell.test.ts).

export const KEY_ACTIONS = {
  't': 'theme:open',
  'T': 'theme:next',
  'j': 'card:next',
  'k': 'card:prev',
  '[': 'lane:prev',
  ']': 'lane:next',
  'a': 'filter:awaiting',
  '/': 'search:focus',
  '?': 'help:toggle',
} as const;

export type KeyAction = (typeof KEY_ACTIONS)[keyof typeof KEY_ACTIONS];

// Fields where a single key is text, not a command. contenteditable="false"
// is not editable, so only true/empty values count.
export const TYPING_SELECTOR = 'input,textarea,select,[contenteditable="true"],[contenteditable=""]';

export interface KeyTarget {
  matches?: (selector: string) => boolean;
  closest?: (selector: string) => unknown;
  blur?: () => void;
}

export interface KeyEventLike {
  key: string;
  metaKey?: boolean;
  ctrlKey?: boolean;
  altKey?: boolean;
  target?: KeyTarget | null;
  preventDefault?: () => void;
}

export type KeyHandler = (e: KeyEventLike) => void;

export interface KeyDispatcher {
  register(action: KeyAction, handler: KeyHandler): void;
  handle(e: KeyEventLike): boolean;
}

export function isTypingTarget(target: KeyTarget | null | undefined): boolean {
  return Boolean(target && target.matches && target.matches(TYPING_SELECTOR));
}

// The action a key event maps to, or null when it must be left alone:
// modifier held, typing in a field, inside a popover (its own keys rule),
// or simply unmapped.
export function resolveKey(e: KeyEventLike): KeyAction | null {
  if (e.metaKey || e.ctrlKey || e.altKey) return null;
  const t = e.target;
  if (isTypingTarget(t)) return null;
  if (t && t.closest && t.closest('[popover]')) return null;
  return KEY_ACTIONS[e.key as keyof typeof KEY_ACTIONS] ?? null;
}

export function createKeyDispatcher(): KeyDispatcher {
  const handlers = new Map<KeyAction, KeyHandler>();
  return {
    register(action: KeyAction, handler: KeyHandler): void {
      handlers.set(action, handler);
    },
    handle(e: KeyEventLike): boolean {
      const t = e.target;
      if (isTypingTarget(t)) {
        // Esc leaves the field; every other key is text.
        if (e.key === 'Escape') {
          if (t && t.blur) t.blur();
          return true;
        }
        return false;
      }
      const action = resolveKey(e);
      if (!action) return false;
      const handler = handlers.get(action);
      if (!handler) return false;
      if (e.preventDefault) e.preventDefault();
      handler(e);
      return true;
    },
  };
}