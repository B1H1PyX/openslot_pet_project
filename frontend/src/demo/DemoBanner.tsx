/** Thin strip on every demo screen: what this is, where the data lives, how to start over. */
import './demo.css'

import { resetState } from './db'

const REPO_URL = 'https://github.com/B1H1PyX/openslot_pet_project'

export default function DemoBanner() {
  function onReset() {
    resetState()
    window.location.assign(`${import.meta.env.BASE_URL}auth/login`)
  }

  return (
    <div className="demo-banner" role="note">
      <span>
        <strong>Демо</strong> · статична версія без сервера: дані живуть лише у вашому браузері.
      </span>
      <span className="demo-banner-links">
        <a href={`${import.meta.env.BASE_URL}../`}>Про проєкт</a>
        <a href={REPO_URL} target="_blank" rel="noreferrer">
          GitHub
        </a>
        <button type="button" onClick={onReset}>
          Скинути демо
        </button>
      </span>
    </div>
  )
}
