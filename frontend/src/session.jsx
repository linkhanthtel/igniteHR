import { createContext, useContext } from 'react'

export const SessionContext = createContext(null)
/** { me, setMe } - me.role is 'admin' or 'employee'; me.is_manager when someone reports to them */
export const useSession = () => useContext(SessionContext)
export const useMe = () => {
  const { me } = useSession()
  return { ...me, isAdmin: me.role === 'admin', hasTeam: me.role === 'admin' || me.is_manager }
}
