// =================================================================
// CAPA: Shared / Config
// Secreto y opciones del JWT.
//
// Antes, si faltaba JWT_SECRET en el .env se usaba el texto fijo 'secret', con el que cualquiera
// podía firmar un token de ADMIN. Ahora:
//   - si JWT_SECRET falta, se genera uno aleatorio al iniciar (los tokens dejan de valer al reiniciar)
//     y se muestra un aviso;
//   - el algoritmo se fija en HS256, de modo que no se aceptan tokens con "alg": "none" ni con otro algoritmo.
// =================================================================
import crypto from 'crypto';

let secreto = process.env.JWT_SECRET;

export const JWT_ALGORITMO = 'HS256' as const;

export function obtenerSecretoJWT(): string {
    if (!secreto) {
        secreto = process.env.JWT_SECRET;
    }
    if (!secreto) {
        secreto = crypto.randomBytes(48).toString('hex');
        console.warn('[seguridad] JWT_SECRET no está definido en el .env: se generó uno aleatorio para esta ejecución.');
    } else if (secreto.length < 32) {
        console.warn('[seguridad] JWT_SECRET tiene menos de 32 caracteres; se recomienda uno más largo.');
    }
    return secreto;
}
