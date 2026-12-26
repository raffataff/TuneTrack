export class StereoVisualizer {
    constructor() {
        this.dataArrayL = null;
        this.dataArrayR = null;
        
        // History Buffer for Correlation Graph
        this.history = [];
        this.maxHistory = 600; 
    }

    draw(ctx, analyzerL, analyzerR, width, height, colors) {
        const bufferLength = analyzerL.fftSize;
        
        // 1. Data Allocation
        if (!this.dataArrayL || this.dataArrayL.length !== bufferLength) {
            this.dataArrayL = new Uint8Array(analyzerL.frequencyBinCount);
            this.dataArrayR = new Uint8Array(analyzerR.frequencyBinCount);
            this.timeDataL = new Float32Array(bufferLength);
            this.timeDataR = new Float32Array(bufferLength);
        }
        
        // 2. Get Data
        analyzerL.getByteFrequencyData(this.dataArrayL);
        analyzerR.getByteFrequencyData(this.dataArrayR);
        analyzerL.getFloatTimeDomainData(this.timeDataL);
        analyzerR.getFloatTimeDomainData(this.timeDataR);

        // 3. Layout: Split screen 60/40
        const topHeight = height * 0.6;
        const botHeight = height * 0.4;
        const botY = topHeight;

        // Draw Divider
        ctx.strokeStyle = '#333';
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(0, topHeight);
        ctx.lineTo(width, topHeight);
        ctx.stroke();

        // 4. Draw Top View (Frequency Balance "Jellyfish")
        // Note: We pass 'topHeight' as the height limit for this function
        this.drawFrequencyBalance(ctx, width, topHeight, colors);

        // 5. Calculate & Update Correlation History
        const correlation = this.calculateCorrelation(this.timeDataL, this.timeDataR);
        this.history.push(correlation);
        if (this.history.length > width) { 
            this.history.shift();
        }

        // 6. Draw Bottom View (Correlation History)
        this.drawCorrelationHistory(ctx, width, botHeight, botY, colors);
    }

    calculateCorrelation(lData, rData) {
        let sumL = 0, sumR = 0, sumLR = 0;
        for (let i = 0; i < lData.length; i += 4) {
            const l = lData[i];
            const r = rData[i];
            sumL += l * l;
            sumR += r * r;
            sumLR += l * r;
        }
        
        const denominator = Math.sqrt(sumL * sumR);
        if (denominator > 0.000001) {
            return sumLR / denominator;
        }
        return 0; 
    }

    drawFrequencyBalance(ctx, width, height, colors) {
        const bufferLength = this.dataArrayL.length;
        const margin = 60;
        const plotWidth = width - margin * 2;
        const centerX = width / 2;

        // --- THE FIX: Anchor to Bottom ---
        // Previous logic: Anchored to Center, grew up (wasting 50% space)
        // New logic: Anchor to 'height' (the divider line), grow up to 'margin'.
        
        // Define the baseline slightly above the actual divider line for aesthetics
        const baselineY = height - 10; 
        
        // Calculate total available vertical space (from baseline to top margin)
        const availableHeight = baselineY - margin;

        // Labels
        ctx.fillStyle = '#666';
        ctx.font = '10px Space Mono';
        
        ctx.textAlign = 'center';
        ctx.fillText('FREQ BALANCE (L vs R)', centerX, margin - 20);
        
        // Move L/R labels to be vertically centered in the available space
        const labelY = margin + availableHeight / 2;
        ctx.textAlign = 'left';
        ctx.fillText('L', margin, labelY);
        ctx.textAlign = 'right';
        ctx.fillText('R', width - margin, labelY);

        const numBands = 64; 
        
        for (let i = 0; i < numBands; i++) {
            const binStart = Math.floor((i / numBands) * bufferLength);
            const binEnd = Math.floor(((i + 1) / numBands) * bufferLength);
            
            let sumL = 0, sumR = 0;
            for (let j = binStart; j < binEnd; j++) {
                sumL += this.dataArrayL[j];
                sumR += this.dataArrayR[j];
            }
            
            const avgL = sumL / (binEnd - binStart);
            const avgR = sumR / (binEnd - binStart);
            
            const denominator = avgR + avgL + 1;
            const balance = (avgR - avgL) / denominator; 
            const magnitude = (avgL + avgR) / 2 / 255;   
            
            // Logarithmic Scaling for height (keeps quiet sounds visible)
            const visualMag = Math.pow(magnitude, 0.4); 

            // Drawing
            const x = centerX + balance * (plotWidth / 2) * 0.9; 
            
            // --- NEW Y CALCULATION ---
            // From Baseline (Bottom) -> Upwards
            const y = baselineY - (visualMag * availableHeight);
            
            // Use custom color or default rainbow
            let fillColor;
            if (colors?.balance) {
                const baseColor = colors.balance;
                const hueShift = (i / numBands) * 60; // Shift hue slightly
                fillColor = this.shiftHue(baseColor, hueShift);
            } else {
                const hue = (i / numBands) * 300; 
                fillColor = `hsla(${hue}, 80%, 60%, 0.8)`;
            }
            
            ctx.fillStyle = fillColor;
            ctx.beginPath();
            
            // Dynamic radius: louder dots are slightly larger
            ctx.arc(x, y, 3 + visualMag * 10, 0, Math.PI * 2);
            ctx.fill();
        }
    }

    shiftHue(hexColor, shift) {
        let r = parseInt(hexColor.substring(1, 3), 16);
        let g = parseInt(hexColor.substring(3, 5), 16);
        let b = parseInt(hexColor.substring(5, 7), 16);
        
        // Normalize to 0-1
        r /= 255;
        g /= 255;
        b /= 255;
        
        const max = Math.max(r, g, b);
        const min = Math.min(r, g, b);
        let h, s, l = (max + min) / 2;

        if (max === min) {
            h = s = 0; // achromatic
        } else {
            const d = max - min;
            s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
            switch (max) {
                case r: h = (g - b) / d + (g < b ? 6 : 0); break;
                case g: h = (b - r) / d + 2; break;
                case b: h = (r - g) / d + 4; break;
            }
            h /= 6;
        }

        h = Math.round((h * 360 + shift) % 360);
        s = Math.round(s * 100);
        l = Math.round(l * 100);
        
        return `hsla(${h}, ${s}%, ${l}%, 0.8)`;
    }

    drawCorrelationHistory(ctx, width, height, startY, colors) {
        ctx.fillStyle = '#0a0a0a';
        ctx.fillRect(0, startY, width, height);

        const midY = startY + height / 2;
        
        // Grid Lines
        ctx.strokeStyle = '#222';
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(0, midY); ctx.lineTo(width, midY); ctx.stroke();
        
        ctx.strokeStyle = '#113311'; 
        const yPlus = startY + 10;
        ctx.beginPath(); ctx.moveTo(0, yPlus); ctx.lineTo(width, yPlus); ctx.stroke();

        ctx.strokeStyle = '#331111'; 
        const yMinus = startY + height - 10;
        ctx.beginPath(); ctx.moveTo(0, yMinus); ctx.lineTo(width, yMinus); ctx.stroke();

        // Labels
        ctx.fillStyle = '#444';
        ctx.font = '9px Space Mono';
        ctx.textAlign = 'right';
        ctx.fillText('+1', width - 5, yPlus + 3);
        ctx.fillText('0', width - 5, midY + 3);
        ctx.fillText('-1', width - 5, yMinus + 3);
        
        ctx.textAlign = 'left';
        ctx.fillStyle = '#666';
        ctx.fillText('PHASE HISTORY', 10, startY + 15);

        if (this.history.length < 2) return;

        ctx.lineWidth = 2;
        const mapY = (val) => midY - (val * (height / 2 - 10)); 

        for (let i = 0; i < this.history.length - 1; i++) {
            const val1 = this.history[i];
            const val2 = this.history[i+1];
            
            const x1 = width - (this.history.length - i);
            const x2 = x1 + 1;
            
            if (x1 < 0) continue; 

            const y1 = mapY(val1);
            const y2 = mapY(val2);

            ctx.beginPath();
            ctx.moveTo(x1, y1);
            ctx.lineTo(x2, y2);
            
            if (val1 < 0) ctx.strokeStyle = colors?.corrBad || '#ff3333';      
            else if (val1 < 0.5) ctx.strokeStyle = colors?.corrWarn || '#ffaa00'; 
            else ctx.strokeStyle = colors?.corrGood || '#00ff88';                 
            
            ctx.stroke();
        }
    }

    reset() {
        this.history = [];
    }
}