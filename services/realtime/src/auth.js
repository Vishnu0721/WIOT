import { createSecretKey } from 'node:crypto'
import { jwtVerify } from 'jose'
import { config } from './config.js'

const secretKey = createSecretKey(Buffer.from(config.secretKey))

/**
 * Verify portal JWT issued by FastAPI (HS256, same WIOT_SECRET_KEY).
 * @param {string} token
 */
export async function verifyAccessToken(token) {
  const { payload } = await jwtVerify(token, secretKey, {
    algorithms: [config.jwtAlgorithm],
  })

  const userId = typeof payload.sub === 'string' ? payload.sub : null
  const role = typeof payload.role === 'string' ? payload.role : null

  if (!userId || !role) {
    throw new Error('Token missing subject or role')
  }

  return {
    userId,
    role,
    exp: payload.exp ?? null,
  }
}
