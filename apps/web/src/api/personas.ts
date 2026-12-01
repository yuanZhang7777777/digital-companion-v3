import { del, get, patch, post } from './client'
import type {
  ConsentRecord,
  ConsentInput,
  Conversation,
  LifeEvent,
  LifeEventInput,
  Persona,
  PersonaPatch,
  PersonaVersion,
  QuickPersonaInput,
  Trait,
  TraitKind,
} from './types'

export const listPersonas = () => get<Persona[]>('/personas')
export const getPersona = (id: string) => get<Persona>(`/personas/${id}`)
export const quickCreatePersona = (input: QuickPersonaInput) =>
  post<Persona>('/personas/quick', input)
export const updatePersona = (id: string, data: PersonaPatch) =>
  patch<Persona>(`/personas/${id}`, data)
export const deletePersona = (id: string) => del<unknown>(`/personas/${id}`)

export const listTraits = (personaId: string) => get<Trait[]>(`/personas/${personaId}/traits`)
export const addTrait = (personaId: string, kind: TraitKind, text: string) =>
  post<Trait>(`/personas/${personaId}/traits`, { kind, text, source_type: 'user_told' })
export const deleteTrait = (id: string) => del<unknown>(`/traits/${id}`)

export const listLifeEvents = (personaId: string) =>
  get<LifeEvent[]>(`/personas/${personaId}/life-events`)
export const addLifeEvent = (personaId: string, data: LifeEventInput) =>
  post<LifeEvent>(`/personas/${personaId}/life-events`, data)
export const updateLifeEvent = (id: string, data: Partial<LifeEventInput>) =>
  patch<LifeEvent>(`/life-events/${id}`, data)
export const deleteLifeEvent = (id: string) => del<unknown>(`/life-events/${id}`)
export const confirmLifeEvent = (id: string) => post<LifeEvent>(`/life-events/${id}/confirm`)

export const listConsent = (personaId: string) =>
  get<ConsentRecord[]>(`/personas/${personaId}/consent`)
export const addConsent = (personaId: string, consent: ConsentInput) =>
  post<ConsentRecord>(`/personas/${personaId}/consent`, consent)
export const revokeConsent = (id: string) => post<ConsentRecord>(`/consent/${id}/revoke`)

export const listVersions = (personaId: string) =>
  get<PersonaVersion[]>(`/personas/${personaId}/versions`)
export const rollbackVersion = (personaId: string, version: number) =>
  post<Persona>(`/personas/${personaId}/versions/${version}/rollback`)

export const createConversation = (personaId: string) =>
  post<Conversation>(`/personas/${personaId}/conversations`)
export const listConversations = (personaId: string) =>
  get<Conversation[]>(`/personas/${personaId}/conversations`)
