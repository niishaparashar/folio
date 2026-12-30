import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import { fileURLToPath } from 'node:url'

export default defineConfig(({ mode }) => {
    const env = loadEnv(mode, process.cwd(), '')
    const proxy = {}
    for (const [service, port] of Object.entries({ auth: 8001, posts: 8002, comments: 8003, ai: 8004 })) {
        const key = service === 'posts' ? 'POST' : service === 'comments' ? 'COMMENT' : service.toUpperCase()
        proxy['/api/' + service] = {
            target: env['DEV_' + key + '_TARGET'] || 'http://localhost:' + port,
            changeOrigin: true,
        }
    }
    return {
        plugins: [react()],
        resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
        server: { proxy },
    }
})
