"""Sun/moon button for the login screen. It presses Light or Dark in Streamlit's own (hidden) theme menu,
so charts, inputs and our colours all switch together and the choice is remembered by the browser."""
import streamlit as st

_ICON = ('<svg class="{0}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" '
         'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{1}</svg>')
_SUN = _ICON.format("sun", '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>')
_MOON = _ICON.format("moon", '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>')
_HTML = f'<button type="button" class="theme-btn" aria-label="Switch between light and dark" title="Light or dark">{_SUN}{_MOON}</button>'

_CSS = """
.theme-btn { position: relative; width: 40px; height: 40px; padding: 0; border-radius: 50%; cursor: pointer;
  background: var(--card); border: 1px solid var(--line); color: var(--ink); transition: background-color .15s var(--ease), transform .15s var(--ease); }
.theme-btn:hover { background: var(--raised); }
.theme-btn:active { transform: scale(.96); }
.theme-btn:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.theme-btn svg { position: absolute; inset: 10px; width: 18px; height: 18px; transition: color .2s var(--ease), transform .4s var(--ease); }
/* light shows the moon, dark shows the sun: the icon is the mode you get by pressing */
.theme-btn .sun { color: light-dark(transparent, var(--ink)); }
.theme-btn .moon { color: light-dark(var(--ink), transparent); }
"""

_JS = """
export default function ({ parentElement }) {
  const button = parentElement.querySelector('button')
  button.onclick = () => {
    const dark = getComputedStyle(document.querySelector('.stApp')).colorScheme === 'dark'
    const menu = document.querySelector('[data-testid="stMainMenuButton"]')
    if (!menu) return
    menu.click()
    setTimeout(() => {  // the menu is drawn on the next tick; options are System, Light, Dark
      document.querySelector('[data-testid="stThemeSwitcher"]')?.children[dark ? 1 : 2]?.click()
      setTimeout(() => { if (menu.getAttribute('aria-expanded') === 'true') menu.click(); button.focus() }, 0)
    }, 50)
  }
}
"""

_toggle = st.components.v2.component("gym_theme_toggle", html=_HTML, css=_CSS, js=_JS, isolate_styles=False)


def render_theme_toggle() -> None:
    _toggle(key="theme_toggle")
