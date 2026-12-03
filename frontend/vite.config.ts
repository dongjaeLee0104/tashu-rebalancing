import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// host: true → 같은 네트워크의 다른 컴퓨터에서도 http://<이 컴퓨터 IP>:5173 으로 접속 가능
export default defineConfig({
  plugins: [react()],
  server: { host: true, port: 5173 },
  preview: { host: true, port: 4173 },
})
