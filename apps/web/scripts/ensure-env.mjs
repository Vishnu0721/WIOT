/**
 * After clone, ensure apps/web/.env exists so local overrides are easy.
 * Safe defaults already ship in .env.development; this copies .env.example once.
 */
import { copyFileSync, existsSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = join(dirname(fileURLToPath(import.meta.url)), '..')
const example = join(root, '.env.example')
const target = join(root, '.env')

if (!existsSync(target) && existsSync(example)) {
  copyFileSync(example, target)
  console.log('Created apps/web/.env from .env.example')
}
