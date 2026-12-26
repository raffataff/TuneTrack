export class SpectrogramVisualizer {
    constructor() {
        // Ring Buffer Data
        this.history = [];
        this.maxHistory = 3000; // Stores ~3000 frames of spectral data (enough for 4k+ width)
        
        // Rendering State
        this.offscreenCanvas = document.createElement('canvas');
        this.offscreenCtx = this.offscreenCanvas.getContext('2d', { alpha: false });
        
        this.minFreq = 20;
        this.maxFreq = 22000;
        this.logScale = true; 
        this.scrollSpeed = 2;

        // Change Detection for Redraw
        this.lastState = {
            minDb: -100,
            maxDb: -5,
            width: 0,
            height: 0,
            colors: { low: '', mid: '', high: '' }
        };
    }

    draw(ctx, analyzer, width, height, minDb = -100, maxDb = -5, colors) {
        const bufferLength = analyzer.frequencyBinCount;
        const sampleRate = analyzer.context.sampleRate;
        
        // 1. Capture Data (Ring Buffer)
        // We must copy data to a new array as getFloatFrequencyData reuses buffer
        const currentData = new Float32Array(bufferLength);
        analyzer.getFloatFrequencyData(currentData);
        
        this.history.push({
            data: currentData,
            sampleRate: sampleRate
        });

        // Maintain buffer size
        if (this.history.length > this.maxHistory) {
            this.history.shift();
        }

        // 2. Check for State Changes (to trigger full redraw)
        const stateChanged = this.hasStateChanged(width, height, minDb, maxDb, colors);
        
        // 3. Resize Canvas if needed
        if (this.offscreenCanvas.width !== width || this.offscreenCanvas.height !== height) {
            this.offscreenCanvas.width = width;
            this.offscreenCanvas.height = height;
        }

        // 4. Render
        if (stateChanged) {
            // Full Redraw from History (Responsive Resize or Re-coloring)
            this.redrawAll(width, height, minDb, maxDb, colors);
        } else {
            // Incremental Update (Scroll + Draw Newest)
            // Shift image left
            this.offscreenCtx.drawImage(this.offscreenCanvas, -this.scrollSpeed, 0);
            
            // Draw newest column at the edge
            const x = width - this.scrollSpeed;
            const latestEntry = this.history[this.history.length - 1];
            this.drawColumn(latestEntry, x, this.scrollSpeed, height, minDb, maxDb, colors);
        }

        // 5. Blit to Screen
        ctx.drawImage(this.offscreenCanvas, 0, 0);
        this.drawFrequencyLabels(ctx, width, height);

        // 6. Update State Cache
        this.updateLastState(width, height, minDb, maxDb, colors);
    }

    hasStateChanged(width, height, minDb, maxDb, colors) {
        const s = this.lastState;
        
        // Check Dimensions
        if (s.width !== width || s.height !== height) return true;
        
        // Check dB Range (with small epsilon for float drift)
        if (Math.abs(s.minDb - minDb) > 0.01 || Math.abs(s.maxDb - maxDb) > 0.01) return true;
        
        // Check Colors
        if (!colors) return false;
        if (colors.low !== s.colors.low) return true;
        if (colors.mid !== s.colors.mid) return true;
        if (colors.high !== s.colors.high) return true;
        
        return false;
    }

    updateLastState(width, height, minDb, maxDb, colors) {
        this.lastState = {
            width, height, minDb, maxDb,
            colors: {
                low: colors?.low || '',
                mid: colors?.mid || '',
                high: colors?.high || ''
            }
        };
    }

    redrawAll(width, height, minDb, maxDb, colors) {
        // Clear background
        this.offscreenCtx.fillStyle = '#000'; 
        this.offscreenCtx.fillRect(0, 0, width, height);

        // Draw from right to left (newest to oldest)
        let x = width - this.scrollSpeed;
        
        for (let i = this.history.length - 1; i >= 0; i--) {
            if (x < -this.scrollSpeed) break; // Off screen left
            
            const entry = this.history[i];
            this.drawColumn(entry, x, this.scrollSpeed, height, minDb, maxDb, colors);
            
            x -= this.scrollSpeed;
        }
    }

    drawColumn(entry, x, w, height, minDb, maxDb, colors) {
        const { data, sampleRate } = entry;
        const bufferLength = data.length;
        const nyquist = sampleRate / 2;

        const logMin = Math.log(this.minFreq);
        const logRange = Math.log(this.maxFreq) - logMin;

        // Draw pixel by pixel vertically
        for (let y = 0; y < height; y++) {
            const yBottom = 1 - (y / height);       
            const yTop = 1 - ((y + 1) / height);
            
            let freqStart, freqEnd;
            if (this.logScale) {
                freqStart = Math.exp(logMin + (yTop * logRange));
                freqEnd = Math.exp(logMin + (yBottom * logRange));
            } else {
                freqStart = this.minFreq + (yTop * (this.maxFreq - this.minFreq));
                freqEnd = this.minFreq + (yBottom * (this.maxFreq - this.minFreq));
            }
            
            let binStart = Math.floor(freqStart / nyquist * bufferLength);
            let binEnd = Math.floor(freqEnd / nyquist * bufferLength);
            
            // Clamp bins
            if (binStart < 0) binStart = 0;
            if (binEnd >= bufferLength) binEnd = bufferLength - 1;
            
            let maxDbVal = -Infinity;
            if (binStart >= binEnd) {
                maxDbVal = data[binStart];
            } else {
                for (let b = binStart; b <= binEnd; b++) {
                    const val = data[b];
                    if (val > maxDbVal) maxDbVal = val;
                }
            }

            // Normalize Intensity
            let intensity = (maxDbVal - minDb) / (maxDb - minDb);
            intensity = Math.max(0, Math.min(1, intensity));

            // Determine Color
            let fillColor;
            if (colors && colors.low && colors.mid && colors.high) {
                if (intensity < 0.5) {
                    fillColor = this.interpolateColor(colors.low, colors.mid, intensity * 2);
                } else {
                    fillColor = this.interpolateColor(colors.mid, colors.high, (intensity - 0.5) * 2);
                }
            } else {
                // Default Blue-Green-Red Hot gradient
                let r, g, b;
                if (intensity < 0.2) { 
                    r = 0; g = 0; b = Math.floor(intensity * 5 * 255);
                } else if (intensity < 0.5) { 
                    r = 0; g = Math.floor((intensity - 0.2) * 3.33 * 255); b = 255;
                } else if (intensity < 0.8) { 
                    r = Math.floor((intensity - 0.5) * 3.33 * 255); g = 255; b = Math.floor((0.8 - intensity) * 3.33 * 255);
                } else { 
                    r = 255; g = Math.floor((1 - intensity) * 5 * 255); b = Math.floor((intensity - 0.8) * 5 * 255); 
                }
                fillColor = `rgb(${r}, ${g}, ${b})`;
            }

            this.offscreenCtx.fillStyle = fillColor;
            this.offscreenCtx.fillRect(x, y, w, 1);
        }
    }
    
    drawFrequencyLabels(ctx, width, height) {
        // ... (Keep existing label code) ...
        ctx.fillStyle = 'rgba(0,0,0,0.85)';
        ctx.fillRect(width - 55, 0, 55, height);
        ctx.fillStyle = '#ccc';
        ctx.font = '10px Space Mono';
        ctx.textAlign = 'right';
        const freqLabels = [50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000];
        const logMin = Math.log(this.minFreq);
        const logMax = Math.log(this.maxFreq);
        const logRange = logMax - logMin;
        freqLabels.forEach(freq => {
            if(freq < this.minFreq || freq > this.maxFreq) return;
            let y;
            if (this.logScale) {
                const norm = (Math.log(freq) - logMin) / logRange;
                y = height - (norm * height);
            } else {
                y = height - ((freq - this.minFreq) / (this.maxFreq - this.minFreq) * height);
            }
            const label = freq >= 1000 ? `${freq/1000}k` : freq;
            ctx.fillText(label, width - 8, y + 3);
            ctx.fillStyle = '#666';
            ctx.fillRect(width - 55, y, 5, 1);
            ctx.fillStyle = '#ccc';
        });
    }

    interpolateColor(color1, color2, t) {
        const hex1 = color1.replace('#', '');
        const hex2 = color2.replace('#', '');
        
        const r1 = parseInt(hex1.substring(0, 2), 16);
        const g1 = parseInt(hex1.substring(2, 4), 16);
        const b1 = parseInt(hex1.substring(4, 6), 16);
        
        const r2 = parseInt(hex2.substring(0, 2), 16);
        const g2 = parseInt(hex2.substring(2, 4), 16);
        const b2 = parseInt(hex2.substring(4, 6), 16);
        
        const r = Math.round(r1 + (r2 - r1) * t);
        const g = Math.round(g1 + (g2 - g1) * t);
        const b = Math.round(b1 + (b2 - b1) * t);
        
        return `rgb(${r}, ${g}, ${b})`;
    }

    reset() {
        if (this.offscreenCtx && this.offscreenCanvas) {
            this.offscreenCtx.clearRect(0, 0, this.offscreenCanvas.width, this.offscreenCanvas.height);
        }
    }
}