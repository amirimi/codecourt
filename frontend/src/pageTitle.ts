import {useEffect} from 'react'

/**
 * The browser tab's title for each page. The server writes the first one, and each screen sets its own as it renders,
 * because LiCode changes pages without reloading. Umami stores these titles, so a title names only what its page shows
 * before an answer. An indexable page shows the title from `app/search_copy.yaml`, which the server wrote first.
 */

export const HOME_TITLE = 'LiCode: code review practice on real open-source changes'
export const JOURNEYS_TITLE = 'Code review journeys · LiCode'
export const ABOUT_TITLE = 'About LiCode, a code review practice site · LiCode'

export function titled(name: string) {
  return `${name.replaceAll('`', '')} · LiCode`
}

/** Set the tab's title. `null` means the page is still loading or failed, so the previous title stays. */
export function useDocumentTitle(title: string | null) {
  useEffect(() => {
    if (title !== null) document.title = title
  }, [title])
}
