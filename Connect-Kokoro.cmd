@echo off
docker network inspect indian-history-tts-net >nul 2>&1 || docker network create indian-history-tts-net
docker update --restart unless-stopped indian-history-tts
docker start indian-history-tts
docker network connect --alias kokoro indian-history-tts-net indian-history-tts
 echo If already connected, the network connect message can be ignored.
docker network inspect indian-history-tts-net
pause
