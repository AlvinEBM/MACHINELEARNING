import jwt from 'jsonwebtoken';
import { JWT_ALGORITMO, obtenerSecretoJWT } from '../config/jwt.config';

type Rol = 'PACIENTE' | 'ADMIN' | 'ADMISION' | 'MEDICO' | 'ENFERMERIA';

interface PayloadJWT {
    id?: number;
    rol?: Rol;
    correo?: string;
    [key: string]: any;
}

export class TokenBuilder {
    private payload: PayloadJWT = {};
    private expiracion: string = '1d';

    conUsuario(idUsuario: number): TokenBuilder {
        this.payload.id = idUsuario;
        return this;
    }

    conRol(rol: Rol): TokenBuilder {
        this.payload.rol = rol;
        return this;
    }

    conCorreo(correo: string): TokenBuilder {
        this.payload.correo = correo;
        return this;
    }

    conExpiracion(tiempo: string): TokenBuilder {
        this.expiracion = tiempo;
        return this;
    }

    firmar(): string {
        return jwt.sign(this.payload, obtenerSecretoJWT(), {
            expiresIn: this.expiracion,
            algorithm: JWT_ALGORITMO,
        } as jwt.SignOptions);
    }
}