export class GoniometerVisualizer {
    constructor() {
        this.mode = 'line';
        this.dataArrayL = null;
        this.dataArrayR = null;
        this.offscreenCanvas = document.createElement('canvas');
        this.offscreenCtx = this.offscreenCanvas.getContext('2d');

        // Trail / Phosphor control (true = trails enabled)
        this.trailsEnabled = true;
    }

    // Public API to toggle trails
    setTrails(enabled) {
        this.trailsEnabled = !!enabled;
        // If disabling trails, fully clear the offscreen buffer to avoid stale ghosting
        if (!this.trailsEnabled && this.offscreenCtx && this.offscreenCanvas) {
            this.offscreenCtx.clearRect(0, 0, this.offscreenCanvas.width, this.offscreenCanvas.height);
        }
    }

    setMode(mode) { this.mode = mode; }

    draw(ctx, analyzerL, analyzerR, width, height, colors, autoGain = false, trailFade = 0.3) {
        if (this.offscreenCanvas.width !== width || this.offscreenCanvas.height !== height) {
            this.offscreenCanvas.width = width;
            this.offscreenCanvas.height = height;
        }

        const bufferLength = analyzerL.fftSize;
        if (!this.dataArrayL || this.dataArrayL.length !== bufferLength) {
            this.dataArrayL = new Float32Array(bufferLength);
            this.dataArrayR = new Float32Array(bufferLength);
        }

        analyzerL.getFloatTimeDomainData(this.dataArrayL);
        analyzerR.getFloatTimeDomainData(this.dataArrayR);

        const centerX = width / 2;
        const centerY = height / 2;
        const radius = Math.min(width, height) * 0.35;

        // STATIC GRID
        this.drawGrid(ctx, centerX, centerY, radius);

        // PHOSPHOR / Trails handling
        if (this.trailsEnabled) {
            // Fade previous frame using destination-out to only affect signal, not background
            this.offscreenCtx.globalCompositeOperation = 'destination-out';
            this.offscreenCtx.fillStyle = `rgba(0, 0, 0, ${trailFade})`; 
            this.offscreenCtx.fillRect(0, 0, width, height);
            this.offscreenCtx.globalCompositeOperation = 'source-over';
        } else {
            // No trails: fully clear the offscreen canvas so each frame is drawn fresh
            this.offscreenCtx.globalCompositeOperation = 'source-over';
            this.offscreenCtx.clearRect(0, 0, width, height);
        }

        const trailColor = colors?.trail || '#004422';
        const traceColor = colors?.trace || '#00ff88';

        // 1. Draw persistent trails into offscreen canvas using trailColor
        const trailColorSet = { ...colors, trace: trailColor };
        if (this.mode === 'line') {
            this.drawLineMode(this.offscreenCtx, this.dataArrayL, this.dataArrayR, bufferLength, centerX, centerY, radius, trailColorSet, autoGain);
        } else {
            this.drawDotMode(this.offscreenCtx, this.dataArrayL, this.dataArrayR, bufferLength, centerX, centerY, radius, trailColorSet, autoGain);
        }

        // 2. Blit trails to main context
        ctx.drawImage(this.offscreenCanvas, 0, 0);

        // 3. Draw the immediate trace directly to main context for "Live" pop
        const traceColorSet = { ...colors, trace: traceColor };
        if (this.mode === 'line') {
            this.drawLineMode(ctx, this.dataArrayL, this.dataArrayR, bufferLength, centerX, centerY, radius, traceColorSet, autoGain);
        } else {
            this.drawDotMode(ctx, this.dataArrayL, this.dataArrayR, bufferLength, centerX, centerY, radius, traceColorSet, autoGain);
        }

        this.drawLabels(ctx, centerX, centerY, radius, width);
    }

    drawGrid(ctx, centerX, centerY, radius) {
        // ... (Keep existing grid code exactly as it is) ...
        ctx.strokeStyle = '#222';
        ctx.lineWidth = 1;
        for (let i = 1; i <= 4; i++) {
            ctx.beginPath();
            ctx.arc(centerX, centerY, radius * (i / 4), 0, Math.PI * 2);
            ctx.stroke();
        }

        ctx.strokeStyle = '#333';
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(centerX - radius, centerY);
        ctx.lineTo(centerX + radius, centerY);
        ctx.moveTo(centerX, centerY - radius);
        ctx.lineTo(centerX, centerY + radius);
        ctx.stroke();

        ctx.strokeStyle = '#2a2a2a';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(centerX - radius * 0.707, centerY - radius * 0.707);
        ctx.lineTo(centerX + radius * 0.707, centerY + radius * 0.707);
        ctx.moveTo(centerX - radius * 0.707, centerY + radius * 0.707);
        ctx.lineTo(centerX + radius * 0.707, centerY - radius * 0.707);
        ctx.stroke();
    }

    drawLabels(ctx, centerX, centerY, radius, width) {
        // ... (Keep existing label code) ...
        ctx.fillStyle = '#888';
        ctx.font = '12px Space Mono';
        ctx.textAlign = 'center';
        
        ctx.fillText('L', centerX - radius - 15, centerY - radius - 10);
        ctx.fillText('R', centerX + radius + 15, centerY - radius - 10);
        ctx.fillText('+S (Wide)', centerX - radius - 20, centerY + 5);
        ctx.fillText('-S', centerX + radius + 20, centerY + 5);
        ctx.fillText('M (Mono)', centerX, centerY - radius - 10);

        ctx.fillStyle = 'rgba(0, 0, 0, 0.7)';
        ctx.fillRect(width - 220, 20, 200, 85);
        ctx.fillStyle = '#ccc';
        ctx.font = '11px Space Mono';
        ctx.textAlign = 'left';
        ctx.fillText('Goniometer (Phase Scope)', width - 210, 40);
        ctx.fillText('• Vertical = Mono', width - 210, 60);
        ctx.fillText('• Horizontal = Out of Phase', width - 210, 75);
        ctx.fillText('• Ball/Cloud = Stereo', width - 210, 90);
    }

    drawLineMode(ctx, dataArrayL, dataArrayR, bufferLength, centerX, centerY, radius, colors, autoGain) {
        let scale = radius * 0.5;
        
        // NEW: Auto Gain Calculation
        if (autoGain) {
            let sumSq = 0;
            // Sample a subset for speed
            for(let k = 0; k < bufferLength; k += 16) {
                sumSq += dataArrayL[k] * dataArrayL[k] + dataArrayR[k] * dataArrayR[k];
            }
            const rms = Math.sqrt(sumSq / (bufferLength / 16));
            
            // Base scale is for full scale signal (RMS ~0.707). 
            // If RMS is 0.07, we want to multiply scale by 10.
            // Clamp min RMS to avoid infinity.
            const target = 0.4; // Target visual size
            const gainFactor = target / (rms + 0.001);
            scale = scale * Math.min(gainFactor, 20); // Max 20x gain
        }

        const step = Math.max(2, Math.floor(bufferLength / 2000));
        ctx.beginPath();
        let started = false;
        
        for (let i = 0; i < bufferLength; i += step) {
            const l = dataArrayL[i];
            const r = dataArrayR[i];
            const x = centerX + (l - r) * scale;
            const y = centerY - (l + r) * scale;

            if (!started) { ctx.moveTo(x, y); started = true; } 
            else { ctx.lineTo(x, y); }
        }
        
        const traceColor = colors?.trace || '#00ff88';
        ctx.lineWidth = 3;
        ctx.strokeStyle = this.hexToRgba(traceColor, 0.25);
        ctx.stroke();
        ctx.lineWidth = 1;
        ctx.strokeStyle = traceColor;
        ctx.stroke();
    }

    drawDotMode(ctx, dataArrayL, dataArrayR, bufferLength, centerX, centerY, radius, colors, autoGain) {
        let scale = radius * 0.5;
        if (autoGain) {
            let sumSq = 0;
            for(let k = 0; k < bufferLength; k += 16) sumSq += dataArrayL[k]**2 + dataArrayR[k]**2;
            const rms = Math.sqrt(sumSq / (bufferLength/16));
            scale = scale * Math.min(0.4 / (rms + 0.001), 20);
        }

        const step = Math.max(4, Math.floor(bufferLength / 1000));
        ctx.fillStyle = colors?.trace || '#00ff88'; 

        for (let i = 0; i < bufferLength; i += step) {
            const l = dataArrayL[i];
            const r = dataArrayR[i];
            const x = centerX + (l - r) * scale;
            const y = centerY - (l + r) * scale;
            ctx.fillRect(x, y, 1.5, 1.5);
        }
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