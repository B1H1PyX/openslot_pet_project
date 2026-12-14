/** Thin strip on every demo screen: what this is, where the data lives, how to start over. */
import './demo.css'

import { useI18n } from '../i18n'
import { resetState } from './db'

const REPO_URL = 'https://github.com/B1H1PyX/openslot_pet_project'

export default function DemoBanner() {
  const { t } = useI18n()
  function onReset() {
    resetState()
    window.location.assign(`${import.meta.env.BASE_URL}auth/login`)
  }

  return (
    <div className="demo-banner" role="note">
      <span>
        <strong>{t('demo.bannerStrong')}</strong>
        {t('demo.banner', { strong: '' })}
      </span>
      <span className="demo-banner-links">
        <a href={`${import.meta.env.BASE_URL}../`}>{t('demo.about')}</a>
        <a href={REPO_URL} target="_blank" rel="noreferrer">
          GitHub
        </a>
        <button type="button" onClick={onReset}>
          {t('demo.reset')}
        </button>
      </span>
    </div>
  )
}
