import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// host: true → 같은 네트워크의 다른 컴퓨터에서도 http://<이 컴퓨터 IP>:5173 으로 접속 가능
export default defineConfig({
  plugins: [react()],
  server: { host: true, port: 5173 },
  preview: { host: true, port: 4173 },
  // 라이브러리(지도·React)를 따로 묶는다: 앱 코드만 바꿔 다시 배포해도 브라우저가 라이브러리는 다시 받지 않음
  build: {
    rollupOptions: {
      output: {
        manualChunks(id: string) {
          if (/node_modules[\/](leaflet|react-leaflet|@react-leaflet)[\/]/.test(id)) return 'map'
          if (/node_modules[\/](react|react-dom|scheduler)[\/]/.test(id)) return 'react'
          return undefined   // 그래프 라이브러리는 그래프 화면과 함께 나중에
        },
      },
    },
  },
})
