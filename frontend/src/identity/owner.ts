import {createContext, useContext} from 'react'

/** The reference of the owner this page shows, or null before `/api/me` has answered. */
export const OwnerContext = createContext<string | null>(null)

export function useOwner() {
  return useContext(OwnerContext)
}
