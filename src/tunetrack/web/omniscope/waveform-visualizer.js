export class WaveformVisualizer {
    constructor() {
        this.dataArrayL = null;
        this.dataArrayR = null;
        
        // Phosphor Layer
        this.offscreenCanvas = document.createElement('canvas');
        this.offscreenCtx = this.offscreenCanvas.getContext('2d');
    }

    draw(ctx, analyzerL, analyzerR, width, height, colors) {
        // 1. Resize Handling
        if (this.offscreenCanvas.width !== width || this.offscreenCanvas.height !== height) {
            this.offscreenCanvas.width = width;
            this.offscreenCanvas.height = height;
        }

        const bufferLength = analyzerL.fftSize;
        
        // 2. Data Allocation
        if (!this.dataArrayL || this.dataArrayL.length !== bufferLength) {
            this.dataArrayL = new Float32Array(bufferLength);
            this.dataArrayR = new Float32Array(bufferLength);
        }

        analyzerL.getFloatTimeDomainData(this.dataArrayL);
        analyzerR.getFloatTimeDomainData(this.dataArrayR);

        // --- LAYER 1: GRID (Static) ---
        const sampleRate = analyzerL.context.sampleRate;
        const windowDurationMs = (bufferLength / sampleRate) * 1000;
        
        this.drawGrid(ctx, width, height, windowDurationMs);

        // --- LAYER 2: PHOSPHOR SCOPE (Offscreen) ---
        
        // A. Fade (Trails)
        this.offscreenCtx.globalCompositeOperation = 'destination-out';
        this.offscreenCtx.fillStyle = 'rgba(0, 0, 0, 0.2)'; // 0.2 = Medium trails
        this.offscreenCtx.fillRect(0, 0, width, height);
        this.offscreenCtx.globalCompositeOperation = 'source-over';

        // B. Triggering (Stabilization)
        // Find the first point where the Left channel crosses zero (rising edge)
        // This locks the wave in place visually.
        const triggerIndex = this.findZeroCrossing(this.dataArrayL, bufferLength);
        
        // C. Draw Waveforms
        this.drawScope(this.offscreenCtx, width, height, triggerIndex, bufferLength, colors);

        // --- LAYER 3: COMPOSITE ---
        ctx.drawImage(this.offscreenCanvas, 0, 0);
    }

    // A simple trigger to stabilize the view
    findZeroCrossing(data, len) {
        const searchLen = Math.floor(len / 2); // Only search first half to ensure we have room to draw
        
        // Simple rising edge detector
        // We look for a point where sample goes from negative to positive
        for (let i = 1; i < searchLen; i++) {
            if (data[i-1] < 0 && data[i] >= 0) {
                // Check slope to avoid false positives on noise
                // The gap must be significant enough
                if (Math.abs(data[i] - data[i-1]) > 0.001) {
                    return i;
                }
            }
        }
        return 0; // No trigger found (draw from start)
    }

    drawGrid(ctx, width, height, durationMs) {
        const halfHeight = height / 2;
        
        // 1. Center Lines (Zero crossing for L/R and Diff)
        // Changed from dark #333 to distinct semi-transparent white
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.2)'; 
        ctx.lineWidth = 1;
        ctx.setLineDash([4, 4]); // Dashed style for better visibility
        
        // Top Graph Center
        ctx.beginPath(); 
        ctx.moveTo(0, halfHeight / 2); 
        ctx.lineTo(width, halfHeight / 2); 
        ctx.stroke();
        
        // Bottom Graph Center
        ctx.beginPath(); 
        ctx.moveTo(0, halfHeight * 1.5); 
        ctx.lineTo(width, halfHeight * 1.5); 
        ctx.stroke();
        
        ctx.setLineDash([]); // Reset dash
        
        // 2. Main Divider (The Horizon Line)
        ctx.strokeStyle = '#666'; // Much brighter grey
        ctx.lineWidth = 1;
        ctx.beginPath(); 
        ctx.moveTo(0, halfHeight); 
        ctx.lineTo(width, halfHeight); 
        ctx.stroke();

        // 3. Labels
        ctx.fillStyle = '#888';
        ctx.font = '10px Space Mono';
        
        // Y-Axis Labels (Linear Amplitude)
        ctx.textAlign = 'left';
        // Top Graph Limits
        ctx.fillText('+1.0', 5, 15);
        ctx.fillText(' 0.0', 5, halfHeight / 2 - 2); // Added zero label
        ctx.fillText('-1.0', 5, halfHeight - 5);
        
        // X-Axis Labels (Time)
        ctx.textAlign = 'right';
        ctx.fillText(`${durationMs.toFixed(1)}ms`, width - 5, height - 5);
        
        // Section Titles
        ctx.fillStyle = '#aaa'; // Slightly brighter title
        ctx.textAlign = 'center';
        ctx.fillText('STEREO INPUT (L/R)', width / 2, 15);
        ctx.fillText('PHASE DIFF (L - R)', width / 2, halfHeight + 15);
    }

    drawScope(ctx, width, height, startIdx, bufferLength, colors) {
        const halfHeight = height / 2;
        const availableSamples = bufferLength - startIdx;
        
        // Optimization: Don't draw more pixels than width
        // Calculate step size to keep performance high at 16k FFT
        const step = Math.max(1, Math.floor(availableSamples / width)); 
        
        // 1. TOP: L (Blue) & R (Pink)
        const centerTop = halfHeight / 2;
        const scale = halfHeight * 0.45; // Leave 10% headroom

        // Draw Left
        ctx.strokeStyle = colors?.left || '#00aaff';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        for (let x = 0; x < width; x++) {
            const index = startIdx + (x * step);
            if (index >= bufferLength) break;
            
            const val = this.dataArrayL[index];
            const y = centerTop - (val * scale);
            
            if (x === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        }
        ctx.stroke();

        // Draw Right (with lower opacity/composite to show overlap)
        const rightColor = colors?.right || '#ff00aa';
        ctx.strokeStyle = rightColor.includes('rgb') ? rightColor : this.hexToRgba(rightColor, 0.8);
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        for (let x = 0; x < width; x++) {
            const index = startIdx + (x * step);
            if (index >= bufferLength) break;
            
            const val = this.dataArrayR[index];
            const y = centerTop - (val * scale);
            
            if (x === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        }
        ctx.stroke();

        // 2. BOTTOM: Difference (Green)
        const centerBot = halfHeight * 1.5;
        
        ctx.strokeStyle = colors?.diff || '#00ff88';
        ctx.lineWidth = 1.5;
        ctx.beginPath();
        for (let x = 0; x < width; x++) {
            const index = startIdx + (x * step);
            if (index >= bufferLength) break;
            
            // Difference Signal: (L - R) / 2
            const val = (this.dataArrayL[index] - this.dataArrayR[index]) * 0.5;
            const y = centerBot - (val * scale); // Use same scale
            
            if (x === 0) ctx.moveTo(x, y);
            else ctx.lineTo(x, y);
        }
        ctx.stroke();
    }

    hexToRgba(hex, alpha) {
        const r = parseInt(hex.substring(1, 3), 16);
        const g = parseInt(hex.substring(3, 5), 16);
        const b = parseInt(hex.substring(5, 7), 16);
        return `rgba(${r}, ${g}, ${b}, ${alpha})`;
    }

    reset() {
        if (this.offscreenCtx && this.offscreenCanvas) {
            this.offscreenCtx.clearRect(0, 0, this.offscreenCanvas.width, this.offscreenCanvas.height);
        }
    }
}