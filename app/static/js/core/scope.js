import { qs } from './api.js';
import { state, periodParams } from './state.js';

// Toda petición de datos de negocio lleva el cliente activo (el servidor lo valida igualmente).
export const scoped = (path, params = {}) => path + qs({ client_id: state.clientId, ...params });
export const withPeriod = (params = {}) => ({ ...periodParams(), ...params });
